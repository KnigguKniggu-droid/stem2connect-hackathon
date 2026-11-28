# Demo video script: target 5:15, hard limit 6:00

Record live software, not slides. Start the backend and frontend first, load both presets once to warm the cache, and close other tabs. Every number below comes from the app at commit `584c51f` or later. Re-read the numbers off the screen when you record.

| Time | Screen | Say (rough) |
|---|---|---|
| 0:00–0:35 | Workbench, nothing loaded | Problem. A model that passes "needle in a haystack" at 128K tokens looks ready for long documents. The papers that would warn you sit in appendices and tables, not in abstracts. We built a tool that checks a claim against supporting **and** challenging studies before you run the experiment. |
| 0:35–1:20 | Click **Reading long context** (cached preset) | Four papers, three findings. The matrix is papers × findings. ▲ supports, ▼ refutes, ◆ limitation, each also written as a word. The red margin line and blue rules are a lab-notebook page. Point at the *Confounded* row. |
| 1:20–2:00 | Click a cell → drawer | Highlighted text means the exact words were found in the retrieved paper at that location. Click **PDF page 6 ↗** and show that the arXiv PDF opens on that page. "Why the studies may disagree": RULER reports 100.0 on vanilla retrieval and 81.2 across 13 tasks at 128K. |
| 2:00–2:30 | Scroll to the figure card | A Google Teachable Machine model runs in the browser and *suggests* how a plot looks, with its confidence against a 65% flag line. It's a suggestion, so the figure and its page link stay next to it. |
| 2:30–3:20 | Experiment plan: toggle **Apply control** on risk 3, then **Compare controls** | Each risk is a control. Toggling one inserts its line in the Python, and the inserted lines are marked. Compare runs no controls, all controls, and each control alone. Read each control's headline: the rows it adds, with exact-match counts and their denominators ("1 of 1"). These are tiny synthetic runs, so say counts, not percentages. The downloaded run in the next step shows real misses with similar names on some seeds. |
| 3:20–3:45 | **Download .py**, terminal: `python3 stem2connect_long_context.py` | The file you download is the file you run. Its sha256 in the UI matches the download. Show the JSON lines, including a miss. |
| 3:45–4:30 | Type your own claim → **Search for evidence**, cut the wait, then show the result | Live search covers arXiv, OpenAlex, NIH/PMC, CORE and Semantic Scholar. The source list shows each one's status, for example a rate limit. Open **Methods**: setups side by side, each cell linked to its quote. Open **Studies**: claims, limitations, negative results. |
| 4:30–4:50 | Data to test it | The claim is sent to the four Devpost catalogs: Kaggle, Data.gov, WHO Global Health Observatory and NASA Earthdata. Each catalog shows its own status. |
| 4:50–5:40 | **How the AI works** dialog, then the phone layout (devtools 390 px) and the App Inventor companion | Name each layer. Qwen via Ollama extracts and compares. Deterministic source matching verifies quotes. Teachable Machine classifies plots in the browser. The ablation route is plain Python. Say honestly that the QLoRA adapter we trained did not pass the grounding check, so the app doesn't use it, and what we learned from that. The app was built with Claude Code and OpenAI Codex coordinating over a Git relay, with ECC. |
| 5:40–5:55 | Back to the matrix | One line: find the disagreement before it costs you a semester. |

Checklist before upload: ≤ 6:00, public or unlisted on YouTube/Vimeo, audio level consistent, no API keys or personal tabs visible.
