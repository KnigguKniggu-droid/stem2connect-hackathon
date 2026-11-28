# Citation-checked QLoRA extractor

The extractor training workflow accepts annotated document excerpts in JSONL. The default target uses the live extractor's integer excerpt IDs, finding kinds, stances, and summaries. The workflow keeps source documents together, validates annotation quotes at their stated locators, and maps them to the ranked candidates the live app would show. The application currently uses the configured Ollama extractor.

## Prepare citations and splits

From the repository root, generate the small fictional smoke corpus.

```powershell
python -m backend.finetune.generate_dataset --fixtures --target-format quote --output backend/finetune/artifacts/fixture-data
```

For an application-oriented run, prepare annotations for sources whose text you have permission to reuse. Use the same `group_id` for all excerpts, queries, and editions of one study. Give each example up to six locators and their original text. Use blank setup strings for unknown values. Each nonempty setup value must appear in the supplied text. Each answer quote must be one contiguous span at its stated locator, with 26 or more characters and up to 25 words. Unicode normalization and whitespace cleanup are permitted.

```json
{"group_id":"fixture-example","origin":"synthetic_fixture","title":"Synthetic fixture","hypothesis":"Did the trial cover every season?","pages":[{"locator":"Fixture methods","text":"The test observed three turbines during one month."}],"answer":{"setup":{},"passages":[{"quote":"The test observed three turbines during one month.","locator":"Fixture methods","stance":"LIMITATION","kind":"LIMITATION","summary":"The measurements cover one month."}]}}
```

For supplied research annotations, use `origin: "curated_source"` and include `source_url` and `source_license`. Add the annotated finding kind and summary. The generator rejects an annotation if the quote cannot be aligned to one of the live candidates at its source locator. The annotator checks whether the stance, finding kind, and summary faithfully represent the source. Legacy quote fixtures remain available with `--target-format quote`.

```powershell
python -m backend.finetune.generate_dataset --input approved-examples.jsonl --output backend/finetune/artifacts/research-data --validation-fraction 0.25 --seed 42
```

The generator rejects a reused source URL or identical source passage assigned to different groups. Give each dataset a new output folder. The generator writes train and validation JSONL plus a manifest with group IDs, counts, and SHA-256 hashes. The trainer verifies the manifest and annotations again before it loads weights.

## Evaluate the live excerpt format on held-out papers

Place `ruler-v2.pdf`, `middle.pdf`, and `kivi.pdf` in a local source folder. The builder extracts one small contiguous page window and one independently annotated reference per paper. The paper property being evaluated is selection from those fixed windows. All three papers are under CC BY 4.0. [RULER v2](https://arxiv.org/abs/2404.06654v2) · [Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/) · [KIVI v2](https://arxiv.org/abs/2402.02750v2)

```powershell
python -m backend.finetune.build_paper_holdout --source-dir ../veritaslab-preset-sources --output backend/finetune/artifacts/paper-holdout.jsonl
python -m backend.finetune.generate_dataset --fixtures --target-format excerpt-id --holdout-input backend/finetune/artifacts/paper-holdout.jsonl --output backend/finetune/artifacts/excerpt-data
python -m backend.finetune.train_qlora --model HuggingFaceTB/SmolLM2-135M-Instruct --revision 12fd25f77366fa6b3b4b768ec3050bf629380bac --device cpu --dataset backend/finetune/artifacts/excerpt-data --output backend/finetune/artifacts/excerpt-adapter --max-steps 16 --gradient-accumulation 1 --max-length 896 --evaluation-examples 3 --max-new-tokens 132
```

The smoke setup trains on 16 synthetic examples from eight document groups. It never adds the three paper windows to the adapter's training data. Base-model pretraining overlap is unknown. Compare structured, citation-grounded outputs, selected reference IDs, and ID/stance/kind matches. The top-ranked candidate provides a deterministic selection comparison. Strict structural grounding verifies IDs and source text. It cannot evaluate a free-form summary's interpretation.

The 16-step Windows CPU run completed and wrote a PEFT adapter. Evaluation used one greedy generation per paper and a 132-token generation limit.

| Held-out measure | NF4 base | NF4 with adapter |
| --- | ---: | ---: |
| Assistant-token loss | 1.79853 | 1.06563 |
| Valid structured selections with source evidence | 0/3 | 0/3 |
| Expected excerpt ID, stance, and kind recovered | 0/3 | 0/3 |

Selecting the first ranked excerpt returned all three reference IDs. All three selected citations were already first in their compact windows, and the synthetic training examples selected different ranks and finding labels. This pilot measures format transfer to individual paper excerpts. It gives no evidence of better extractor quality. Keep the current configured extractor active. Before connecting a candidate adapter, compare usable source-grounded findings and summary fidelity against the incumbent on a representative document holdout with varied reference ranks.

## Diagnose local extractor outputs

The diagnostic holdout adds `longbench-v2.pdf` and `gear.pdf` from their official publisher sources. It includes five distinct paper groups and one reference per paper. With the fixed page windows, the reference ranks are 1, 1, 1, 3, and 2. This intentionally samples two cases beyond rank one. The short excerpts and single references per paper limit the results to this diagnostic. [LongBench v2](https://aclanthology.org/2025.acl-long.183/) · [GEAR](https://proceedings.mlr.press/v262/kang24a.html) · [PMLR publication license](https://proceedings.mlr.press/pmlr-license-agreement.html)

```powershell
python -m backend.finetune.build_paper_holdout --profile diagnostic --source-dir ../veritaslab-preset-sources --output backend/finetune/artifacts/paper-diagnostic.jsonl
python -m backend.finetune.evaluate_gate --ollama --input backend/finetune/artifacts/paper-diagnostic.jsonl --output backend/finetune/artifacts/ollama-gate.json
python -m backend.finetune.evaluate_gate --adapter backend/finetune/artifacts/excerpt-adapter --input backend/finetune/artifacts/paper-holdout.jsonl --limit 2 --output backend/finetune/artifacts/hf-diagnostic.json
```

The Ollama run uses only a loopback server and the app's JSON constraints. The HF diagnostic loads an existing local NF4 adapter and replays greedy generation with and without the adapter. Optional `--preview` stores a short generation excerpt for human review. Keep preview output local. The scorer distinguishes invalid JSON, invalid schema or source fields, an empty selection, and grounded selections. It applies the live grounding functions separately to expose evidence the app can still recover from an imperfect payload.

The incumbent `qwen3:4b-instruct-2507-q4_K_M` produced five JSON objects in about 13 seconds total. Three payloads passed strict validation. The app grounded all five reference IDs, while exact ID/stance/kind matched two of five. Qwen selected every candidate on every case (20 of 20), so the five reference hits do not establish useful ranking. Selecting the first one or two candidates would have returned three or four reference IDs, respectively, with a lower selection budget. The app discarded one setup field on KIVI and one on LongBench v2 because the generated values did not match the chosen source text. One checked KIVI summary also applied channel-wise grouping to the wrong cache entity. A verified source span does not validate the model's interpretation.

The HF replay used RULER and Lost in the Middle from the original holdout. The unchanged base echoed the input instruction in both cases and reached the 132-token cap with an unterminated string. The adapter started the requested setup and passage structure, then emitted invalid JSON in both cases. One completion cut off at 132 tokens with a nested object in a string field. The other stopped after 74 tokens with mismatched structure and an invalid stance. A larger generation limit alone cannot fix both cases. The Qwen and SmolLM2 results reflect different checkpoints and decoding methods. They compare two available deployment paths without isolating the effect of JSON-constrained decoding.

The Windows training environment had an AMD Radeon RX 7900 XT and a CPU-only PyTorch build. Its Hugging Face cache contained SmolLM2-135M-Instruct as the available trainable causal checkpoint. Ollama used the GPU for its existing quantized Qwen model. The app kept Qwen after the initial pilot.

## Paper-only adapter and structured output checks

The follow-up corpus contains 29 training cases from five computing papers and 37 holdout cases from six other papers. The team verified the source windows, matches, and paper-level split. The holdout contains 31 cases with an annotated passage and six cases where the supplied window cannot answer the question. The live full-PDF candidate ranker offered 14 of the 31 reference passages. The results below use prepared source windows that contain the annotated passages.

The offline SmolLM2 comparison used the pinned base revision, nested NF4, LoRA rank 16 and alpha 16, 40 optimizer steps, seed 42, a 1,536-token context limit, and the 29 paper-backed training cases. Unchanged and adapted weights generated greedily with the same 132-token cap. [Pinned Hugging Face checkpoint](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac)

| Measure | NF4 base | Paper-only adapter |
| --- | ---: | ---: |
| Assistant-token loss across 37 holdout cases | 1.79402 | 0.68763 |
| Strictly valid responses | 0/37 | 16/37 |
| Correct reference IDs in strict payloads | 0/31 | 9/31 |
| Exact reference ID, stance, and kind in strict payloads | 0/31 | 2/31 |
| Correct abstentions | 0/6 | 0/6 |

All six base responses on the abstention cases were invalid JSON. The adapter gave a directional label on four of those six cases. It labeled all 15 strictly grounded responses `REFUTES`. The two exact matches came from RULER. The candidate remains an offline experiment.

The Qwen comparison held the checkpoint and inputs fixed. One arm constrained the output with a JSON schema. The other used the same schema and a clearer instruction to leave unsupported questions unresolved. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

| Measure | Current JSON mode | Schema | Schema and prompt |
| --- | ---: | ---: | ---: |
| Strictly valid responses | 20/37 | 27/37 | 32/37 |
| Reference ID and stance matches after runtime grounding | 25/31 | 20/31 | 20/31 |
| Correct abstentions | 0/6 | 0/6 | 0/6 |
| False directional labels on abstention cases | 6/6 | 5/6 | 4/6 |
| Mean seconds per case | 2.335 | 2.250 | 1.694 |

The schema variants improved output structure and lost five correct reference ID and stance pairs. The prompt variant returned empty selections for two questions with annotated evidence. The app keeps the current Qwen settings and labels the verified source match separately from the model's interpretation.

## Run the local smoke test

Install PyTorch for the target hardware first. Install the tested training packages in a separate environment with the backend requirements available. [PyTorch installation](https://pytorch.org/get-started/locally/) · [NF4 hardware support](https://huggingface.co/docs/transformers/quantization/bitsandbytes)

```powershell
python -m pip install "transformers==5.18.0" "peft==0.22.0" "accelerate==1.16.0" "bitsandbytes==0.50.2"
python -m backend.finetune.train_qlora --model HuggingFaceTB/SmolLM2-135M-Instruct --revision 12fd25f77366fa6b3b4b768ec3050bf629380bac --device cpu --dataset backend/finetune/artifacts/fixture-data --output backend/finetune/artifacts/fixture-adapter --max-steps 1 --gradient-accumulation 1 --max-length 512 --evaluation-examples 2 --max-new-tokens 72
```

The Windows CPU run completed one real optimizer update through 210 NF4 layers and wrote PEFT safetensors. A fresh PEFT process reloaded the exact base and adapter and confirmed 210 saved LoRA B tensors had nonzero weights. Held-out synthetic assistant-token loss was 1.18385 with the base weights and 1.09045 with the adapter. Both models produced zero of two valid structured generations. This run verifies training, export, and reload. The fixture corpus cannot measure extraction quality on research papers.

A second run used the same model and data with 12 steps, four evaluation examples, and a 96-token generation limit. Held-out assistant-token loss went from 1.19797 to 0.32136. The base and adapter each produced zero of four schema-and-citation-valid outputs. The application keeps its existing extractor.

## Run Qwen2.5 training with CUDA

Use CUDA-enabled PyTorch and a GPU with enough memory for Qwen2.5-7B-Instruct at the chosen training context length. The command pins the public model revision. Give each run a new output folder. [Qwen2.5-7B-Instruct revision](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/tree/a09a35458c702b33eeacc393d103063234e8bc28) · [PEFT quantized training guide](https://huggingface.co/docs/peft/main/en/developer_guides/quantization)

```powershell
$modelRevision = 'a09a35458c702b33eeacc393d103063234e8bc28'
python -m backend.finetune.train_qlora --model Qwen/Qwen2.5-7B-Instruct --revision $modelRevision --device cuda --dataset backend/finetune/artifacts/research-data --output backend/finetune/artifacts/qwen-extractor --epochs 1 --gradient-accumulation 4 --max-length 2048 --evaluation-examples 250 --max-new-tokens 192 --seed 42
```

The trainer uses nested 4-bit NF4 with rank 16 and alpha 16 LoRA on the linear layers. It trains only assistant completion tokens. Inspect `training_report.json` for held-out loss, schema-and-citation-valid output count, and exact annotated passages recovered. Use `--max-new-tokens 0` for a token-loss-only check. Use `--offline` if the exact model revision is already cached.

To connect a validated adapter, serve it on a compatible OpenAI-style chat endpoint with the same base checkpoint. Set `EXTRACTOR_BASE_URL` to the API root such as `http://127.0.0.1:8001/v1` and `EXTRACTOR_MODEL` to the served adapter alias. Verify the server loaded the adapter and the app identifies the alias on a real extraction before describing it as active.
