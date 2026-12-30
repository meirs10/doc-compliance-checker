# Design decisions

| Decision | Why | Alternative considered |
|---|---|---|
| Read the whole document, no RAG | Retrieval returns the best matches and can silently skip a violation. "No violations found" is only meaningful if everything was read. | RAG pipeline. Set aside for now; it could later fetch related passages for the final verdict. |
| Size decides the path | A strong model reading a short text in one go is simple and accurate. Accuracy drops as inputs grow, so large documents are read in small chunks. | One path for every size. |
| Direct path limit of 10,000 tokens | Asked for every violation in a long text, a model may list some and stop. A low limit keeps the direct path to short documents. This is a starting guess. | 40,000 tokens; or going section by section on the direct path too. |
| Small LLM flags, smart LLM decides | The first pass aims to miss nothing (recall). The second removes false alarms (precision). | The smart LLM for everything. |
| One rule per judging call | Results are easy to trace, retry and explain. | All rules in one prompt. |
| An LLM rewrites the user's rules, and the user has the last word | People type rules as notes or requests. A clearly written rule is simpler for the judging LLMs. The user can accept, change or decline each suggestion, so the meaning stays theirs. | Sending the raw rule text. |
| A rule is only its wording, with no scope label, examples or lists | Simple for the user to approve. The first plan was a guide with a scope (one passage or the whole document), what counts and tricky examples. The price: judging has to tell from the wording whether something forbidden or something missing breaks the rule. | The guide of the first plan. |
| All rules are rewritten in one call | A person's rules help explain each other. In the evaluation this was faster for all four models, at about half the cost or less, and best with the chosen model. | One call per rule, with the other rules as background. |
| Sonnet 5.6 rewrites the rules | 90 of 90 good rewrites for half a cent per user. Results are in the README. | Haiku 5.5 and GPT-6 Luna: cheaper, 84 of 90. GLM 5.3 Flash: sometimes returned no usable list. |
| Code validates quotes | A model can invent or alter a quote. Checking the text is exact and free. | Asking a model to check. |
| A quote found in exactly one other block gets its block ID corrected | The text is real and only the location was wrong, so a manual review would be wasted. With several matches the right place is unclear, so the finding becomes `needs_review`. | Marking every mismatch `needs_review`. Fuzzy matching, which could accept "50 km" where the document says "60 km". |
| `needs_review` as a fourth outcome | An uncertain finding should be visible, not counted as a violation or hidden. | Only violated, passed and not checked. |
| No special handling when a document produces very many candidates | It may never happen. `Judgment.candidate_count` records the number so the evaluation can show it. | Sending the whole section once most of it is flagged. |
| OpenRouter as the provider | One key gives access to several model vendors, so a model can be swapped in `.env`, for example if one refuses military text. | Calling one vendor directly. |
| One `contracts.py` for all components | Components can be built separately and still fit together. Frontend types are generated from it. | Separate types per component. |
| SQLite with JSON records | No server to install, and the records are the same objects the code uses. | PostgreSQL; plain files. |
| Polling once a second for progress | Simple to build and explain. | Server-sent events. |
