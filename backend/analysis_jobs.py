"""Manage background analyses while their clients reconnect."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from time import monotonic
from typing import Literal
import uuid

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from .schemas import AnalysisResponse


JobStatus = Literal["queued", "running", "completed", "failed", "canceled", "timed_out"]
JobStage = Literal["queued", "query_expansion", "literature_search", "paper_review", "cross_paper_synthesis", "saving"]
_STAGES = {stage: index for index, stage in enumerate((
    "queued", "query_expansion", "literature_search", "paper_review", "cross_paper_synthesis", "saving",
))}
_JOB_ID = re.compile(r"[a-f0-9]{32}")
_ACTIVE = {"queued", "running"}
_TERMINAL_DETAIL = {
    "failed": "The analysis could not be completed. Start a new search to retry.",
    "canceled": "The analysis was canceled.",
    "timed_out": "The analysis reached its time limit. Start a new search to retry.",
}
_DEFAULT_TIMEOUT = 600
_TERMINAL_TTL = 1800
_NO_STORE = {"Cache-Control": "no-store"}
Runner = Callable[[str, str, Callable[[JobStage], None]], Awaitable[AnalysisResponse]]


class AnalysisJobSnapshot(BaseModel):
    job_id: str
    status: JobStatus
    stage: JobStage
    elapsed_seconds: float
    detail: str | None = None


class _Completion(BaseModel):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    elapsed_seconds: float = Field(ge=0, allow_inf_nan=False)


@dataclass(slots=True)
class _Job:
    job_id: str
    fingerprint: str
    started_at: float
    status: JobStatus = "queued"
    stage: JobStage = "queued"
    finished_at: float | None = None
    task: asyncio.Task[None] | None = None
    deadline: asyncio.TimerHandle | None = None

    def snapshot(self) -> AnalysisJobSnapshot:
        stop = self.finished_at if self.finished_at is not None else monotonic()
        return AnalysisJobSnapshot(
            job_id=self.job_id, status=self.status, stage=self.stage,
            elapsed_seconds=round(stop - self.started_at, 3), detail=_TERMINAL_DETAIL.get(self.status),
        )

    def finish(self, status: JobStatus) -> None:
        if self.status in _ACTIVE:
            self.status = status
            self.finished_at = monotonic()
            if self.deadline is not None:
                self.deadline.cancel()


def _timeout_seconds() -> int:
    try:
        configured = int(os.environ.get("ANALYSIS_JOB_TIMEOUT_SECONDS", _DEFAULT_TIMEOUT))
    except ValueError:
        return _DEFAULT_TIMEOUT
    return configured if 1 <= configured <= 900 else _DEFAULT_TIMEOUT


def _fingerprint(hypothesis: str, domain: str) -> str:
    content = json.dumps([hypothesis, domain], separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _invalid_job() -> HTTPException:
    return HTTPException(status_code=404, detail="Analysis job not found.", headers=_NO_STORE)


def _busy() -> HTTPException:
    return HTTPException(
        status_code=429, detail="The analysis service is busy. Try again shortly.",
        headers={**_NO_STORE, "Retry-After": "3"},
    )


def _validate_job_id(job_id: str) -> None:
    if not _JOB_ID.fullmatch(job_id):
        raise _invalid_job()


class AnalysisJobs:
    def __init__(
        self, cache_dir: Callable[[], Path], save: Callable[[AnalysisResponse], None],
        run: Runner, *, running_limit: int = 2, queued_limit: int = 2,
        registry_limit: int = 64, deadline_seconds: float | None = None,
    ):
        self._cache_dir = cache_dir
        self._save = save
        self._run = run
        self._slots = asyncio.Semaphore(running_limit)
        self._task_limit = running_limit + queued_limit
        self._registry_limit = registry_limit
        self._deadline_seconds = _timeout_seconds() if deadline_seconds is None else deadline_seconds
        self._jobs: dict[str, _Job] = {}

    def _result_path(self, job_id: str) -> Path:
        return self._cache_dir() / f"{job_id}.json"

    def _completion_path(self, job_id: str) -> Path:
        return self._cache_dir() / ".jobs" / f"{job_id}.json"

    def _completion(self, job_id: str) -> _Completion | None:
        try:
            if not self._result_path(job_id).is_file():
                return None
            with self._completion_path(job_id).open("rb") as marker:
                return _Completion.model_validate_json(marker.read(1024))
        except (OSError, ValidationError):
            return None

    @staticmethod
    def _saved_snapshot(job_id: str, completion: _Completion) -> AnalysisJobSnapshot:
        return AnalysisJobSnapshot(
            job_id=job_id, status="completed", stage="saving", elapsed_seconds=completion.elapsed_seconds,
        )

    def _save_completion(self, job: _Job, result: AnalysisResponse) -> None:
        # An existing result without a marker may be a legacy ID or an interrupted save.
        marker = self._completion_path(job.job_id)
        if self._result_path(job.job_id).exists() or marker.exists():
            raise FileExistsError("The analysis job ID is already reserved.")
        marker.parent.mkdir(parents=True, exist_ok=True)
        temporary = marker.with_name(f".{uuid.uuid4().hex}.tmp")
        try:
            self._save(result.model_copy(update={"query_id": job.job_id}))
            completed = _Completion(fingerprint=job.fingerprint, elapsed_seconds=round(monotonic() - job.started_at, 3))
            temporary.write_text(completed.model_dump_json(), encoding="utf-8")
            temporary.replace(marker)
        finally:
            temporary.unlink(missing_ok=True)

    def _discard_expired(self) -> None:
        oldest = monotonic() - _TERMINAL_TTL
        for job_id, job in tuple(self._jobs.items()):
            if job.finished_at is not None and job.finished_at < oldest and job.task.done():
                self._jobs.pop(job_id)

    def _reserve(self) -> None:
        self._discard_expired()
        if sum(not job.task.done() for job in self._jobs.values()) >= self._task_limit:
            raise _busy()
        if len(self._jobs) >= self._registry_limit:
            retired = [job for job in self._jobs.values() if job.finished_at is not None and job.task.done()]
            if not retired:
                raise _busy()
            self._jobs.pop(min(retired, key=lambda job: job.finished_at).job_id)

    def start(self, job_id: str, hypothesis: str, domain: str) -> AnalysisJobSnapshot:
        _validate_job_id(job_id)
        fingerprint = _fingerprint(hypothesis, domain)
        self._discard_expired()
        if job := self._jobs.get(job_id):
            if fingerprint == job.fingerprint:
                return job.snapshot()
        elif completed := self._completion(job_id):
            if fingerprint == completed.fingerprint:
                return self._saved_snapshot(job_id, completed)
        elif not (self._result_path(job_id).exists() or self._completion_path(job_id).exists()):
            self._reserve()
            job = _Job(job_id, fingerprint, monotonic())
            job.task = asyncio.create_task(self._execute(job, hypothesis, domain))
            job.deadline = asyncio.get_running_loop().call_later(self._deadline_seconds, self._expire, job)
            self._jobs[job_id] = job
            return job.snapshot()
        raise HTTPException(status_code=409, detail="Analysis job ID is already in use.", headers=_NO_STORE)

    def snapshot(self, job_id: str) -> AnalysisJobSnapshot:
        _validate_job_id(job_id)
        self._discard_expired()
        if job := self._jobs.get(job_id):
            return job.snapshot()
        if completed := self._completion(job_id):
            return self._saved_snapshot(job_id, completed)
        raise _invalid_job()

    def cancel(self, job_id: str) -> AnalysisJobSnapshot:
        _validate_job_id(job_id)
        if (job := self._jobs.get(job_id)) and job.status in _ACTIVE:
            job.finish("canceled")
            job.task.cancel()
            return job.snapshot()
        return self.snapshot(job_id)

    @staticmethod
    def _expire(job: _Job) -> None:
        if job.status in _ACTIVE:
            job.finish("timed_out")
            job.task.cancel()

    async def _execute(self, job: _Job, hypothesis: str, domain: str) -> None:
        def advance(stage: JobStage) -> None:
            if job.status == "running" and _STAGES.get(stage, -1) > _STAGES[job.stage]:
                job.stage = stage

        deadline = job.started_at + self._deadline_seconds
        try:
            async with self._slots:
                if job.status != "queued":
                    return
                if monotonic() >= deadline:
                    job.finish("timed_out")
                    return
                job.status = "running"
                result = await self._run(hypothesis, domain, advance)
                if job.status != "running":
                    return
                if monotonic() >= deadline:
                    job.finish("timed_out")
                    return
                advance("saving")
                self._save_completion(job, result)
                job.finish("completed")
                self._jobs.pop(job.job_id, None)
        except asyncio.CancelledError:
            job.finish("canceled")
        except Exception:
            # An upstream error may include user text. Keep snapshots generic.
            job.finish("failed")

    async def close(self) -> None:
        tasks = [job.task for job in self._jobs.values() if not job.task.done()]
        for job in self._jobs.values():
            job.finish("canceled")
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._jobs.clear()
