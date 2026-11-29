# STEM2Connect AI Hackathon · Scientific Research

The research workbench turns a hypothesis into a source-linked comparison, an experiment pre-mortem, and a runnable Python starter. It searches for supporting and challenging evidence, shows how studies differ, and carries selected controls into the experiment export.

## Run locally

Use Python 3.11 or newer, Node.js 22.12.0 or newer, and an installed Ollama server for local model inference. Presets and dataset browsing also work without model inference. The default development services listen on localhost.

### Backend

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt
Copy-Item .env.example .env
.venv/Scripts/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

On macOS or Linux, use `.venv/bin/python` and `cp .env.example .env`. Match `OLLAMA_EXTRACTOR_MODEL` and `OLLAMA_SYNTHESIZER_MODEL` in `.env` to the local model names in `ollama list`. The tested extractor and synthesizer were `qwen3:4b-instruct-2507-q4_K_M`. The long-context demo runner defaults to `qwen2.5:0.5b`. Set `OLLAMA_BENCHMARK_MODEL` to change it. Each model endpoint can also be configured independently with the OpenAI-compatible variables in `.env.example`.

For a trained extractor, set `EXTRACTOR_BASE_URL` to the OpenAI-compatible API root, such as `http://127.0.0.1:8001/v1`, and set `EXTRACTOR_MODEL` to the served alias. Set `EXTRACTOR_API_KEY` if the server requires it. To enable a hosted extractor fallback, explicitly set all three of `EXTRACTOR_FALLBACK_BASE_URL`, `EXTRACTOR_FALLBACK_MODEL`, and `EXTRACTOR_FALLBACK_API_KEY` in the backend `.env`. Extraction tries the primary endpoint, the hosted fallback, and then Ollama in that order. Each OpenAI-compatible endpoint must accept JSON-object chat responses. Synthesis uses its own endpoint settings and Ollama fallback.

The read timeout defaults to 42 seconds for each provider attempt. To change it, set `MODEL_TIMEOUT_SECONDS` in `.env` and restart the backend. A request may try more than one provider, and live analysis makes multiple model requests.

Set `LIVE_PAPER_LIMIT` to review a smaller or larger prefix of ranked search results. The default is 9 and the supported range is 1–12. Each source receives the same query depth. A smaller limit can leave out useful papers. `LIVE_EXTRACT_CONCURRENCY` sets the number of extraction requests in flight per analysis. The default is 3 and the supported range is 1–4. Set it to match the extraction service's capacity. Invalid settings use the defaults. Restart the backend after editing `.env`. Both settings apply to live searches only.

Use one backend process for background searches. It runs up to two jobs and queues up to two more. `ANALYSIS_JOB_TIMEOUT_SECONDS` sets the time limit for each job, including its wait in the queue. The default is 600 seconds. The supported range is 1–900 seconds.

### Frontend

```text
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [the local workbench](http://localhost:3000). The Next.js server proxies `/api` and `/static` to the backend. Set `BACKEND_ORIGIN` before starting Next.js when the backend runs on another address. The [App Inventor companion](mobile/README.md) uses the same responsive workbench.

Live Question and Hypothesis searches show the phase reached by the backend. Reload the same Workbench URL to reconnect. The URL carries an opaque ID that grants access to its result on this instance. An in-flight search requires its original backend process. A completed search reopens after restart when the backend uses the same analysis cache.

## Research workflow

1. Enter a question or hypothesis. The application expands it into supporting and challenging queries. Draft abstract mode lets you select up to four claims for separate searches. Its literature sources include OpenAlex, NIH/PMC, CORE, Semantic Scholar, arXiv, OpenAIRE, Europe PMC, and DataCite. Crossref can resolve an explicit DOI. Workbench deduplicates by DOI and title and reports provider status.
2. Review the evidence matrix. Expand reported claims, setup, limitations, and negative results when the analysis found source support. The model selects numbered excerpts. The backend supplies the quotation and its PDF page or named section locator. Unsupported setup fields stay blank. Review the passage to assess whether it supports the interpretation. Open the risk sources to see the excerpts behind a recommended control.
3. Open figures. A locally fine-tuned Teachable Machine-compatible model suggests one of four plot appearances in the browser. Its top label matched six of eight labeled panels in a held-out paper check. All 12 unsupported figures in that check scored below the 65% cutoff. Check the source figure before drawing a conclusion. [Plot evaluation and source credits](docs/plot-evaluation.md)
4. Review the pre-mortem and select controls. Each registered control explains what the code changes beside the suggested mitigation. Download the generated Python starter or run the benchmark in the workbench. For a live quantization or long-context result with verified evidence and no runnable controls, use **Run synthetic baseline**. Benchmark results use synthetic inputs.

The long-context and quantization templates can apply registered controls. Other research topics get an illustrative synthetic starter alongside the source-linked pre-mortem.

Two named Wind Energy Science tables support direct numeric checks. Include the DOI, table, exact conditions, metric, and threshold in one question. Try “According to 10.5194/wes-11-3273-2026, in Table 5 at LG, was the point estimate of the with-PE wind speed bias at 62 m below −0.075 m/s?” The Workbench checks the publisher XML and shows the table value and confidence interval half-width separately. Changing 62 m to 63 m leaves the comparison unresolved. The same path covers hub-height wind speed MAE and MSD in [Table D2](https://wes.copernicus.org/articles/9/495/2024/#App1.Ch1.S4.T5). Other table layouts and statistical comparisons require separate evidence checks. [Table 5](https://wes.copernicus.org/articles/11/3273/2026/#Ch1.T5)

Two publisher articles also support direct checks of published prose. The wind study binds ordered RMSE values to the stated turbulence conditions in the exact “respectively” clause. The soil-moisture study links the scope and reported value from the same publisher paragraph and preserves separate field and satellite citations. These paths require the specific DOI, a supported metric and condition, and one numeric threshold. [Wind results](https://wes.copernicus.org/articles/10/1943/2025/#Ch1.S5) · [Soil results](https://hess.copernicus.org/articles/30/5999/2026/#Ch1.S3.SS3)

The Workbench also checks exact rows and columns in two further publisher tables. Atmospheric Measurement Techniques Table 3 separates mean bias, mean RMSE and standard deviation for the Picarro reference at Beijing IAP. Sensors Table 5 reports soil-specific field RMSE for Ukraine profile 1. Ask if SSCL field RMSE was below 0.045 m³/m³ at 10 cm in DOI `10.3390/s26113291`. The 10 cm row supports the claim, the 90 cm row refutes it, and 50 cm stays Untested. [AMT Table 3](https://amt.copernicus.org/articles/18/4871/2025/#Ch1.T3) · [Sensors Table 5](https://zenodo.org/records/20643048/preview/sensors-26-03291.pdf#page=12)

OpenAIRE reported 2,064 directly aggregated endpoints in 2025. Workbench requests a bounded set of Graph records per query. A broad search can reserve one shortlist slot for an independently discovered DOI with a relevant title and an abstract or full-text location. [OpenAIRE Graph 2025 review](https://www.openaire.eu/openaire-graph-year-in-review-2025)

When a question names a DOI, the workbench can recover a verified version-of-record PDF from a supported open repository or a pinned publisher copy. It reports abstract-only coverage when it cannot open a full source. Check both the cited source and the experimental setting before relying on a number.

The **Reading long context** and **Low-bit inference** presets compare eight research papers. A **Quote found in source** label identifies words matched at the listed source location. A **Cited summary** uses project-written wording and links to the exact PDF page. The low-bit inference preset uses these summaries for KVQuant v6 and SKVQ v3. Each includes three original chart redraws with paper and table locators. To regenerate those two presets, run `python -m backend.build_presets <scratch-directory>` from the repository root. The **Maize deficit irrigation** preset compares four source-checked studies and separates yield from irrigation water productivity. Its Python starter illustrates reporting with synthetic values. The file in `shared/mock_response.json` contains an illustrative example of the response shape.

The dataset browser queries the four catalogs linked from Devpost Resources. Choose entries from Kaggle, Data.gov, WHO Global Health Observatory, or NASA Earthdata. Each result links to the owning service for access and terms. [Devpost Resources](https://stem2connect-online-hackathon.devpost.com/resources)

Run `python backend/examples/nasa_evapotranspiration.py` from the repository root to follow one Earthdata result into a public NASA subset. The script uses only the Python standard library and checks the collection, granule, units, and pixel quality. Its July 3–10, 2020 sample near Greeley, Colorado gives mean evapotranspiration of 14.46 mm across 25 adjacent pixels. The sample has no crop mask. It provides regional context for the maize preset. [NASA MOD16A2GF v061](https://doi.org/10.5067/MODIS/MOD16A2GF.061) · [ORNL subset service](https://doi.org/10.3334/ORNLDAAC/1600)

## AI contributions and training

| Tool | Contribution |
| --- | --- |
| OpenAI Codex | Application implementation, source validation, tests, and the GitHub relay. |
| Claude Code | With William: built the story site and the research workbench frontend (`frontend/src/story/`, `frontend/src/workbench/`) from William's designs and his own earlier components, the experiment-control ablation route (`backend/ablation.py`) and its tests, macOS end-to-end testing, and relay coordination. |
| [ECC 2.2.3](https://github.com/affaan-m/ECC/releases/tag/v2.2.3) | Development skills for configuring the agents and reviewing build, types, tests, and source changes. |
| Qwen via Ollama | Search expansion, structured extraction, cross-paper comparison, and pre-mortem suggestions. |
| Google AI Mode | Helped review the concept, literature coverage, citation failure cases, and model evaluation. The team checked its suggestions against primary sources and local tests. |
| Google Teachable Machine and TensorFlow.js | Supplied the original four-class export and the browser inference format. The team fine-tuned the dense classifier head locally and kept the original backbone. |
| Hugging Face Transformers, PEFT, and bitsandbytes | Supplies the reproducible NF4 QLoRA training workflow and the Hugging Face base model used for the CPU smoke run. |
| MIT App Inventor | Editable mobile WebViewer project with a configurable workbench address. |

The [QLoRA evaluation](backend/finetune/README.md) covers paper-grouped datasets, NF4 training, and the decoder comparison. The full 7B adapter produced valid responses for 37 of 37 held-out prompts. It matched the exact excerpt, direction, and finding type in 15 of 31 scored cases. A new false direction failed the deployment gate. The running API uses stock Qwen through Ollama by default.

A verified excerpt confirms the words at its locator. Readers still need to check whether the conditions apply. For supported single-DOI percentage questions, the workbench checks the setting and threshold against a matching full-text passage or a supported structured table. It reports the question as unresolved when the corresponding source check cannot decide. Other table layouts and claims that require several passages need further validation.

## Earlier work and frontend credits

Disclosed under the hackathon's New work rule. These existed before the hackathon and were adapted during it:

- **William's own earlier projects.** The study-cover formations (ring, spiral, helix) come from Sheetwork, William's earlier personal site. The motion pieces used in the story site also come from his earlier work: the camera rail, 3D text placement, card formations, UI morph, page transition, pixel mark, word ring and glass header. During the hackathon they were rebuilt around the twelve real study covers and the workbench.
- **Open-source code and fonts.** three.js (MIT). The HTML-on-3D placement follows the matrix maths of three.js's CSS3DRenderer (MIT). The control springs follow Emil Kowalski's apple-design notes (MIT). The workbench motion durations and curves follow IBM Carbon motion (Apache-2.0). IBM Plex Sans and Plex Mono are under the SIL Open Font License 1.1, with copies in `frontend/public/fonts/`. lucide-react icons are under ISC.
- **Ideas only, no code copied.** The card formations take ideas from premotio.com, the word ring from olhalazarieva.com, the pixel mark from eduardbodak.com, the page rise from Studio Loop, and the UI morph from a prompt by @twoclipping on prompt-motion.com.

The frontend design and code are © 2026 William Lu, all rights reserved (see `LICENSE`).

## Research source credits

Research and catalog access comes from the services named in the workflow above. The [long-context preset](backend/presets/long-context.json) and [low-bit inference preset](backend/presets/quantization.json) identify the cached citation locations and the tables behind each project redraw. The four original KVQuant and SKVQ summaries cite [KVQuant v6 p. 1](https://arxiv.org/pdf/2401.18079v6#page=1), [KVQuant v6 p. 7](https://arxiv.org/pdf/2401.18079v6#page=7), [SKVQ v3 p. 1](https://arxiv.org/pdf/2405.06219v3#page=1), and [SKVQ v3 p. 2](https://arxiv.org/pdf/2405.06219v3#page=2). The [maize irrigation preset](backend/presets/maize-irrigation.json) links to four further studies. The [shared preset catalog](shared/presets.json) lists all three presets. The [plot evaluation notes](docs/plot-evaluation.md) credit the papers whose panels were used for the classifier check.

The NeedleBench excerpts come from Mo Li, Songyang Zhang, Taolin Zhang, Haodong Duan, Yunxin Liu, and Kai Chen, *NeedleBench: Evaluating LLM Retrieval and Reasoning Across Varying Information Densities* (TMLR, 2025). The project normalizes excerpt whitespace and redraws the three Qwen2.5-7B overall scores from Table 1. The cached evidence and redraw cite the v3 edition. [NeedleBench v3](https://arxiv.org/abs/2407.11963v3) · [PDF page 5](https://arxiv.org/pdf/2407.11963v3#page=5) · [PDF page 7 and Table 1](https://arxiv.org/pdf/2407.11963v3#page=7) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## Verify

```text
python -m unittest discover -s backend/tests
python -m unittest discover -s backend/finetune
npm --prefix frontend run build
```

This project is an entry in the Scientific Research track. [Official rules](https://stem2connect-online-hackathon.devpost.com/rules) · [Schedule](https://stem2connect-online-hackathon.devpost.com/details/dates)
