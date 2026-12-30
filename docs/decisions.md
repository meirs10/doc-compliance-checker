# Design decisions

| Decision | Why | Alternative considered |
|---|---|---|
| Read the whole document, no RAG | Retrieval returns the best matches and can silently skip a violation. "No violations found" is only meaningful if everything was read. | RAG pipeline. Set aside for now; it could later fetch related passages for the final verdict. |
| Size decides the path | A strong model reading a short text in one go is simple and accurate. Accuracy drops as inputs grow, so large documents are read in small chunks. | One path for every size. |
| Direct path limit of 10,000 tokens | Asked for every violation in a long text, a model may list some and stop. A low limit keeps the direct path to short documents. This is a starting guess. | 40,000 tokens; or going section by section on the direct path too. |
| Small LLM flags, smart LLM decides | The first pass aims to miss nothing (recall). The second removes false alarms (precision). | The smart LLM for everything. |
| One rule per call | Results are easy to trace, retry and explain. | All rules in one prompt. |
| The user approves a guide for each rule | Rules are often vague. A guide with tricky examples makes the meaning explicit and helps the small LLM spot violations that contain no number. | Sending the raw rule text. |
| Two rule scopes, passage and document | "Must include a revision history" cannot be judged from one passage and has no quote to show. | Treating every rule as a passage rule. |
| Code validates quotes | A model can invent or alter a quote. Checking the text is exact and free. | Asking a model to check. |
| `needs_review` as a fourth outcome | An uncertain finding should be visible, not counted as a violation or hidden. | Only violated, passed and not checked. |
| No special handling when a document produces very many candidates | It may never happen. `Judgment.candidate_count` records the number so the evaluation can show it. | Sending the whole section once most of it is flagged. |
| OpenRouter as the provider | One key gives access to several model vendors, so a model can be swapped in `.env`, for example if one refuses military text. | Calling one vendor directly. |
| One Docker container for the UI and the API | The API already serves the built UI, so one command starts everything and the reviewer needs only Docker. It runs as a non-root user and is reachable only from the same computer, because the app has no login. | Separate containers for the UI and the API; installing Python and Node by hand. |
| One `contracts.py` for all components | Components can be built separately and still fit together. Frontend types are generated from it. | Separate types per component. |
| SQLite with JSON records | No server to install, and the records are the same objects the code uses. | PostgreSQL; plain files. |
| Polling once a second for progress | Simple to build and explain. | Server-sent events. |
