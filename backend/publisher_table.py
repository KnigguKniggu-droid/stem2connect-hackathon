"""Resolve signed threshold claims from exact publisher table cells."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import operator
import re
from typing import Literal

import httpx

from .cals_cells import CalsTable, read_cals_table
from .fetcher import USER_AGENT, requested_dois_in
from .parser import _assert_public, _bounded_body
from .publisher_catalog import PUBLISHER_TABLES
from . import publisher_sensors_table as sensors
from .schemas import TableMeasurement


_XML_LIMIT = 1024 * 1024
_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_SIGNED = rf"[+-]?{_NUMBER}"
_CELL = re.compile(rf"(?P<point>{_SIGNED})(?:\s*±\s*(?P<ci>{_NUMBER}))?")
_UNITS = {"m/s": "m/s", "m s-1": "m/s", "°": "°", "degrees": "°"}
_RELATIONS = {
    "<": operator.lt, "below": operator.lt, "under": operator.lt, "less than": operator.lt,
    "<=": operator.le, "≤": operator.le, "at most": operator.le,
    ">": operator.gt, "above": operator.gt, "greater than": operator.gt, "more than": operator.gt,
    ">=": operator.ge, "≥": operator.ge, "at least": operator.ge,
    "=": operator.eq, "==": operator.eq, "equal to": operator.eq, "exactly": operator.eq,
}
_OP = "|".join(re.escape(name) for name in sorted(_RELATIONS, key=len, reverse=True))
_COMPARISON = rf"(?P<relation>{_OP})\s*(?P<threshold>{_SIGNED})\s*"
_THRESHOLD = rf"{_COMPARISON}(?P<unit>m/s|m s-1|degrees|°)\s*[?.]?"
_VERB = r"(?:(?:is|was) )?"
_LG_COMPARISON = re.compile(
    rf"in table 5 (?:at|for) (?:the )?lg(?: lidar(?: location)?)?,? {_VERB}"
    r"the point estimate of (?:the )?(?P<simulation>with[ -]pe|without[ -]pe|no[ -]wf) "
    r"(?P<metric>wind (?:speed|direction) bias) at (?:an altitude of |altitude )?"
    rf"(?P<altitude>{_NUMBER})\s*m {_VERB}{_THRESHOLD}"
)
_WAKE_COMPARISON = re.compile(
    rf"in table d2,? {_VERB}(?:the )?(?P<model>[a-z][a-z0-9-]{{0,24}}) "
    r"(?P<statistic>mean absolute error|mean signed difference|mae|msd) "
    rf"for hub[ -]height wind speed {_VERB}{_THRESHOLD}"
)
_STATISTICS = {
    "mean absolute error": ("mae", "Mean absolute error"),
    "mean signed difference": ("msd", "Mean signed difference"),
}
_LG_KEY = "wes-lg-table-5"
_AMT_KEY = "amt-beijing-table-3"
_AMT_BODY_HEADER = ("Sensors", "RMSE", "Bias", "RMSE", "Bias", "RMSE", "Bias", "RMSE", "Bias")
_AMT_WINDOW = r"24[ -]h(?:our)? running[ -]mean"
_AMT_CORRECTIONS = {
    "environment- and drift-corrected sense-iap": "sense-iap-env + drift-corrected",
    "sense-iap-env + drift-corrected": "sense-iap-env + drift-corrected",
    "manufacturer's senseair-corrected": "senseair-corrected",
    "senseair-corrected": "senseair-corrected",
}
_AMT_GROUP = "|".join(map(re.escape, _AMT_CORRECTIONS))
_AMT_SCOPE = rf"for (?:the )?(?P<group>{_AMT_GROUP}) readings against picarro at beijing-iap"
_AMT_MEAN = r"(?:was |is )?(?:the )?mean co2 (?P<metric>bias|rmse)(?: itself)?"
_AMT_CUTOFF = rf"{_COMPARISON}ppm"
_AMT_COMPARISONS = (
    re.compile(rf"{_AMT_MEAN} {_AMT_CUTOFF} {_AMT_SCOPE}"),
    re.compile(rf"{_AMT_MEAN} {_AMT_SCOPE} {_AMT_CUTOFF}"),
)


@dataclass(frozen=True)
class PublisherClaimResult:
    state: Literal["verified", "unresolved", "unavailable"]
    detail: str
    stance: Literal["SUPPORTS", "REFUTES"] | None = None
    measurement: TableMeasurement | None = None


@dataclass(frozen=True)
class _Claim:
    row: str
    row_path: tuple[str, ...]
    column: tuple[str, ...]
    metric: str
    unit: str
    threshold: str
    relation: str


def _normalized(text: str) -> str:
    return " ".join(text.replace("−", "-").split()).casefold()


def _normalized_path(path: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(map(_normalized, path))


def publisher_table_intent(hypothesis: str) -> str | None:
    """Route an explicitly named table even when its comparison cannot be parsed."""
    dois = requested_dois_in(hypothesis)
    if len(dois) != 1:
        return None
    query = _normalized(hypothesis)
    if dois[0] == sensors.DOI and sensors.parse_sensors_claim(query, _OP) is not None:
        return sensors.TABLE_KEY
    for key, source in PUBLISHER_TABLES.items():
        label = re.escape(source["label"].casefold())
        if dois[0] != source["doi"]:
            continue
        if re.search(rf"\b{label}\b", query):
            return key
        if key == _AMT_KEY and re.search(r"\bco[2₂]\b", query) and re.search(r"\b(?:bias|rmse)\b", query) and re.search(
            r"\b(?:beijing-iap|picarro|sense-iap|senseair)\b", query,
        ):
            return key
    return None


def _strip_doi(query: str, doi: str, label: str) -> str:
    identifier = rf"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?{re.escape(doi)}"
    prefix = rf"^(?:according to |(?:in|for) (?:the )?(?:paper|study|doi) ){identifier}, "
    query = re.sub(prefix, "", query, count=1)
    prefix = rf"^(in {re.escape(label)}) (?:of|in) (?:(?:the )?(?:paper|study) )?{identifier},? "
    return re.sub(prefix, r"\1 ", query, count=1)


def _parse_amt_claim(hypothesis: str, doi: str) -> _Claim | None:
    query = _normalized(hypothesis).replace("₂", "2").replace("’", "'")
    window_prefix = re.match(rf"^in the {_AMT_WINDOW} evaluation ", query)
    if window_prefix:
        query = query[window_prefix.end():]
    query = _strip_doi(query, doi, "table 3")
    query = re.sub(r"^in table 3,? ", "", query, count=1)
    question, _, follow_up = query.partition("?")
    follow_up = follow_up.strip().rstrip(".")
    if follow_up == "use the reported mean and keep its sign":
        follow_up = ""
    window_note = re.fullmatch(rf"use the {_AMT_WINDOW} evaluation", follow_up)
    window_suffix = re.search(rf" (?:in|under) the {_AMT_WINDOW} evaluation[.]?$", question)
    if window_suffix:
        question = question[:window_suffix.start()]
    if (follow_up and not window_note) or not (window_prefix or window_note or window_suffix):
        return None
    for pattern in _AMT_COMPARISONS:
        if match := pattern.fullmatch(question.rstrip(".")):
            metric = "Mean CO₂ bias" if match["metric"] == "bias" else "Mean CO₂ RMSE"
            column = (_AMT_CORRECTIONS[match["group"]], match["metric"])
            return _Claim("mean", ("data type", "sensors"), column, metric, "ppm", match["threshold"], match["relation"])
    return None


def _parse_claim(table_key: str, hypothesis: str) -> _Claim | None:
    source = PUBLISHER_TABLES[table_key]
    if table_key == _AMT_KEY:
        return _parse_amt_claim(hypothesis, source["doi"])
    query = _strip_doi(_normalized(hypothesis), source["doi"], source["label"].casefold())
    match = (_LG_COMPARISON if table_key == _LG_KEY else _WAKE_COMPARISON).fullmatch(query)
    if match is None:
        return None
    unit = _UNITS[match["unit"]]
    if table_key == _LG_KEY:
        metric = match["metric"]
        speed = metric == "wind speed bias"
        if unit != ("m/s" if speed else "°"):
            return None
        label = "m s-1" if speed else "°"
        return _Claim(match["altitude"], ("altitude [m]",),
                      (f"{metric} [{label}]", match["simulation"].replace("-", " ")),
                      metric.capitalize() + " point estimate", unit, match["threshold"], match["relation"])
    if unit != "m/s":
        return None
    statistic = match["statistic"]
    abbreviation, label = next(pair for name, pair in _STATISTICS.items() if statistic in (name, pair[0]))
    return _Claim("hub-height wind speed [m s-1]", (), (match["model"], abbreviation),
                  label, unit, match["threshold"], match["relation"])


async def _fetch_table_xml(url: str) -> bytes:
    async with asyncio.timeout(12):
        await _assert_public(url)
        async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as response:
                response.raise_for_status()
                media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
                if (response.status_code != 200 or str(response.url) != url
                        or media_type not in {"application/xml", "text/xml"}):
                    raise ValueError("The publisher did not return XML at its exact article URL")
                return await _bounded_body(response, _XML_LIMIT)


def _scope_verified(table: CalsTable, table_key: str) -> bool:
    caption = _normalized(table.caption)
    if table_key == _LG_KEY:
        return bool(re.search(r"\blg lidar location\b", caption))
    if table_key == _AMT_KEY:
        return (
            "co2 concentration" in caption and "compared to those from picarro" in caption
            and "at the beijing-iap" in caption and "(unit: ppm)" in caption
            and _normalized(table.footnote) == "* according to the statistical results of 24 h running means."
        )
    return "mean absolute error (mae) and mean signed difference (msd)" in caption


def _matching_rows(table: CalsTable, table_key: str, claim: _Claim) -> list[str]:
    if table_key != _LG_KEY:
        return [row for row in table.rows if _normalized(row) == claim.row]
    altitude = Decimal(claim.row)
    return [row for row in table.rows
            if re.fullmatch(_NUMBER, _normalized(row)) and Decimal(_normalized(row)) == altitude]


def _quantity(value: str, unit: str) -> str:
    value = value.replace("-", "−")
    return f"{value}°" if unit == "°" else f"{value} {unit}"


def _bind_table(table: CalsTable, table_key: str, claim: _Claim) -> PublisherClaimResult:
    label = table.label
    if not _scope_verified(table, table_key) or _normalized_path(table.headers[0]) != claim.row_path:
        return PublisherClaimResult("unavailable", f"The requested scope could not be verified in {label}.")
    rows = _matching_rows(table, table_key, claim)
    columns = [path for path in table.headers[1:] if _normalized_path(path) == claim.column]
    if len(rows) != 1 or len(columns) != 1:
        return PublisherClaimResult("unresolved", f"{label} has no unique cell for the requested conditions.")
    row, column = rows[0], columns[0]
    cell = table.cell(row, column)
    text = _normalized(cell.text) if cell else ""
    match = _CELL.fullmatch(text)
    if not match:
        return PublisherClaimResult("unresolved", f"{label} has no verifiable point estimate for that cell.")
    if match["ci"] is not None and (
        table_key != _LG_KEY or not re.search(r"\b95\s*%\s+confidence interval\b", _normalized(table.caption))
    ):
        return PublisherClaimResult("unresolved", f"The uncertainty in that {label} cell could not be verified.")
    value = format(Decimal(match["point"]), "f")
    threshold = format(Decimal(claim.threshold), "f")
    ci = format(Decimal(match["ci"]), "f") if match["ci"] is not None else None
    sd = None
    supports = _RELATIONS[claim.relation](Decimal(value), Decimal(threshold))
    stance = "SUPPORTS" if supports else "REFUTES"
    if table_key == _LG_KEY:
        row_header, row_value = table.headers[0][0], row
        column_header = f"LG lidar location · {column[-1]}"
        conditions = f"at LG, {row} m, for the {column[-1]} simulation"
    elif table_key == _AMT_KEY:
        spread = table.cell("SD", column)
        if spread is None or not re.fullmatch(_NUMBER, _normalized(spread.text)):
            return PublisherClaimResult("unresolved", f"The standard deviation in {label} could not be verified.")
        sd = format(Decimal(_normalized(spread.text)), "f")
        row_header, row_value = table.headers[0][-1], row
        column_header = " › ".join(column)
        conditions = f"for {column[0]} against Picarro at Beijing-IAP using 24 h running means"
    else:
        row_header, row_value = "Reported variable", row.split("[", 1)[0].strip()
        column_header = " › ".join(column)
        conditions = f"for {column[0]} {row_value.lower()}"
    measurement = TableMeasurement(
        value=value, unit=claim.unit, metric_header=claim.metric, row_header=row_header,
        row_value=row_value, column_header=column_header, publisher_table=table_key, ci95_half_width=ci,
        standard_deviation=sd,
    )
    relation = f"{claim.relation} {_quantity(threshold, claim.unit)}"
    metric_display = claim.metric[0].lower() + claim.metric[1:]
    detail = (f"{label} reports a {metric_display} of {_quantity(value, claim.unit)} {conditions}. "
              f"This {stance.lower()} the requested comparison ({relation}).")
    return PublisherClaimResult("verified", detail, stance, measurement)


async def resolve_publisher_claim(
    table_key: str, hypothesis: str, *, on_review: Callable[[], None] | None = None,
) -> PublisherClaimResult:
    if table_key == sensors.TABLE_KEY:
        return await _resolve_sensors_claim(hypothesis, on_review)
    if publisher_table_intent(hypothesis) != table_key or (claim := _parse_claim(table_key, hypothesis)) is None:
        return PublisherClaimResult("unresolved", "Give one exact table condition, metric, unit, and threshold.")
    source = PUBLISHER_TABLES[table_key]
    try:
        data = await _fetch_table_xml(source["xml_url"])
    except (httpx.HTTPError, TimeoutError, OSError, ValueError):
        return PublisherClaimResult("unavailable", "The exact publisher XML is temporarily unavailable.")
    if on_review is not None:
        on_review()
    if source.get("xml_sha256") and sha256(data).hexdigest() != source["xml_sha256"]:
        return PublisherClaimResult("unavailable", "The publisher XML differs from the verified version.")
    body_header = _AMT_BODY_HEADER if table_key == _AMT_KEY else ()
    table = read_cals_table(data, source["doi"], source["xml_table_id"], first_body_header=body_header)
    if table is None or _normalized(table.label) != source["label"].casefold():
        return PublisherClaimResult("unavailable", "The exact DOI and table structure could not be verified.")
    return _bind_table(table, table_key, claim)


async def _resolve_sensors_claim(hypothesis: str, on_review: Callable[[], None] | None) -> PublisherClaimResult:
    claim = sensors.parse_sensors_claim(_normalized(hypothesis), _OP)
    if claim is None:
        return PublisherClaimResult("unresolved", "Give one exact Ukraine field RMSE condition, method, unit, and threshold.")
    try:
        scope = await sensors.fetch_sensors_scope(on_review)
    except (httpx.HTTPError, TimeoutError, OSError, RuntimeError, ValueError):
        return PublisherClaimResult("unavailable", "Could not verify Sensors Table 5 on PDF page 12 and its sensor depths on page 5.")
    profile, depth = int(claim["profile"]), int(claim["depth"])
    if depth not in scope.depths:
        shallow, deep = scope.depths
        return PublisherClaimResult(
            "unresolved",
            f"PDF page 5 reports sensors at {shallow} cm and {deep} cm in Ukraine profile {profile}. "
            f"Table 5 on PDF page 12 gives no SSCL RMSE for {depth} cm in that profile.",
        )
    row, value = scope.cells[profile, depth]
    relation, threshold = claim["relation"], claim["threshold"]
    matches = _RELATIONS[relation](Decimal(value), Decimal(threshold))
    detail = (
        f"Table 5 on PDF page 12 reports {value} {sensors.UNIT} for SSCL field RMSE "
        f"in Ukraine profile {profile} at {depth} cm. "
        f"The value {'meets' if matches else 'fails'} the requested criterion ({relation} {threshold} {sensors.UNIT})."
    )
    measurement = TableMeasurement(
        value=value, unit=sensors.UNIT, metric_header="Field RMSE", row_header="Field Test",
        row_value=row, column_header="SSCL", publisher_table=sensors.TABLE_KEY,
    )
    return PublisherClaimResult("verified", detail, "SUPPORTS" if matches else "REFUTES", measurement)
