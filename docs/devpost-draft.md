# Devpost description (draft; the team edits before submitting)

**Primary track: Scientific Research**

## Inspiration
Negative results, protocol differences and caveats are usually in a paper's tables, figures and limitations, not its abstract. A student who plans an experiment from abstracts can spend weeks on a design that an earlier study already showed was confounded.

## What it does
You enter a research question, hypothesis or draft abstract. The app searches arXiv, OpenAlex, NIH/PMC, CORE and Semantic Scholar with a supporting query and a challenging query, then reads open full text where it can.
- **Evidence matrix:** papers × findings, with each study's stance. Every excerpt is kept only if its exact words are found at its PDF page or PMC section, and each locator opens the source.
- **Methods comparison:** each paper's model, data, metric and setup side by side, with the quote each value came from.
- **Plot suggestions:** a Google Teachable Machine model running in the browser suggests one of four plot appearances (diverging, high-variance, saturating, clean) for each figure. It always shows its confidence, and it's labelled a suggestion.
- **Experiment plan:** risks to your experiment, ranked. Turning on a control patches a runnable Python starter script. The ablation view runs the synthetic benchmark with no controls, all controls, and each control alone, and shows what each one changes.
- **Data to test it:** the four Devpost catalogs, Kaggle, Data.gov, WHO Global Health Observatory and NASA Earthdata, queried from your claim.
- Three cached presets work without an Ollama model: **Reading long context**, **Low-bit inference**, and **Maize deficit irrigation**. A phone layout and an MIT App Inventor companion open the same workbench. The companion workflow was tested in MIT's Web Emulator.

## How we built it
Kartikeya built asynchronous paper retrieval, PyMuPDF and JATS parsing, deterministic quote verification, and synthesis with Qwen through Ollama in FastAPI. OpenAI Codex assisted. William built the Next.js Story and workbench from his own designs and adapted components from his earlier work. He built the control-ablation route with Claude Code. The plot model uses Teachable Machine and TensorFlow.js. The separate QLoRA evaluation uses Hugging Face Transformers and PEFT. The coding agents coordinated through commit-pinned Git relay messages.

## Challenges
- Local models on a laptop are slow. A live search took about 4 minutes on our Mac, so we raised the proxy timeout and made fallbacks visible instead of silent.
- Semantic Scholar rate-limits, so the app shows each provider's status rather than hiding partial results.
- Our QLoRA extractor adapter did not produce grounded outputs on held-out papers, so the app uses the base model. We report that instead of claiming the adapter works.

## What we learned
We learned that a matching quote can describe a different experiment. In one live test, an abstract's 94% detection figure led to the wrong conclusion. The paper reported 97% at the requested setting. The workbench now checks that narrowly scoped result and leaves a missing scope unresolved. We also learned to test figure flags on real paper panels and to measure evidence accuracy separately from whether a model returns valid JSON.

## Built with
Next.js, React, TypeScript, FastAPI, Python, PyMuPDF, httpx, Ollama (Qwen), Google Teachable Machine, TensorFlow.js, Hugging Face Transformers, PEFT, MIT App Inventor.

## AI disclosure
- **Claude Code (Anthropic):** William's workbench frontend, the ablation route and tests, macOS testing, and relay coordination.
- **OpenAI Codex:** Kartikeya's backend, the presets, the QLoRA workflow and the App Inventor companion.
- **ECC 2.2.3:** agent harness plugin installed at project scope for both agents. Kartikeya used its skills with Codex for build, type, test and source review. On William's side it was installed partway through the build and wasn't active for that Claude Code session.
- **In the product:** Qwen via Ollama for query expansion, extraction and comparison, and Google Teachable Machine for plot suggestions.
