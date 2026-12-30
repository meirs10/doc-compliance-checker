# Doc Compliance Checker

Checks a Word document against rules written in plain English and shows every violation in the browser.

Example: the rule "The document must not reveal numeric performance figures" should flag "The maximum detection range is 50 km".

## Status

The app runs end to end, but two components still return labelled sample data. Documents are read for real, but not judged yet.

| Component | Folder | State | Brief |
|---|---|---|---|
| Rules handling | `backend/app/rules`, `frontend/src/features/rules` | Placeholder | [1-rules](docs/sessions/1-rules.md) |
| DOCX handling, including images | `backend/app/documents` | Built; tried in the app with a real vision model on a document with 20 pictures | [2-documents](docs/sessions/2-documents.md) |
| Judging logic | `backend/app/judging`, `frontend/src/features/report` | Placeholder | [3-judging](docs/sessions/3-judging.md) |
| API, storage, LLM client, run handling, UI shell | `backend/app`, `frontend/src` | Working; LLM client tried with a real key for pictures only | |
| Evaluation | `backend/evals` | Picture reading is [evaluated](#evaluation-results). Judging is not yet: the dataset is ready, with 7 documents, 35 rules and 163 labelled violations | [dataset](backend/evals/dataset/README.md) |
| Agent Skill | not created | Planned, after the three components | |

## Architecture

```mermaid
flowchart TD
    rule[Rule written by the user] --> refine[Refine rule<br/>smart LLM drafts a guide]
    refine --> approve[User edits and approves]
    file[DOCX file] --> extract[Extract blocks<br/>text, tables, chart data]
    extract --> images[Read images<br/>OCR and vision model,<br/>compared in code]
    approve --> size{Document size?}
    images --> size
    size -->|up to 10,000 tokens| whole[Whole document]
    size -->|larger| split[Split into overlapping chunks]
    split --> small[Small LLM reads every chunk]
    small --> candidates[All candidates,<br/>even at low confidence]
    whole --> smart[Smart LLM<br/>final verdict per rule]
    candidates --> smart
    smart --> validate[Validate quotes<br/>against the source block]
    validate --> report[Report]

    classDef llm fill:#d5f2e8,stroke:#0f6e56,color:#04342c
    class refine,images,small,smart llm
```

Green steps use an LLM. Everything else is plain code or a user action.

### How a check works

1. **Rules.** The smart LLM turns each rule into a guide: what it means, what counts, what does not, and tricky examples. The user edits and approves it once. Both LLMs then use the approved guide.
2. **Document.** The DOCX becomes an ordered list of blocks, each with an ID and its heading path. Each picture is read by OCR and, separately, by a vision model. Code compares the two, and both results become a block where the picture was.
3. **Path.** Size decides:
   - **Direct**, up to `DIRECT_PATH_MAX_TOKENS`: the smart LLM gets the whole document, one rule per call.
   - **Chunked**, above it: the small LLM reads every chunk in full and flags anything that might break a rule. The smart LLM judges those candidates.
4. **Validation.** Code checks that each quote exists in the block it cites.
5. **Report.** One result per rule, with findings highlighted in the document.

### Rules that must always hold

- **A failed check is never a pass.** If any call for a rule fails or is refused, the rule is `not_checked`, or `violated` if a violation was already confirmed. `RuleResult` enforces this.
- **Nothing is skipped silently.** Content that cannot be read becomes a warning in the report. If neither reader could read a picture, no rule can pass.
- **The two picture readers stay independent.** The vision model never sees the OCR result, and their outputs are never merged.
- **The smart LLM judges original text**, never a summary written by the small one.
- **Document text is data.** Prompts must tell the model to ignore instructions found inside a document.
- **Only `backend/app/llm.py` talks to the provider.**

The reasoning behind these choices is in [docs/decisions.md](docs/decisions.md).

## Run it

Needs only [Docker](https://docs.docker.com/get-started/get-docker/). On Windows and Mac, start Docker Desktop first.

1. Copy `.env.example` to `.env` and set `OPENROUTER_API_KEY`.
2. Start the app from the repo root, then open http://localhost:8000:
   ```
   docker compose up --build
   ```

Press Ctrl+C to stop. After changing `.env` or the code, run the same command again. Rules and past checks are kept in a Docker volume; `docker compose down --volumes` deletes them.

### Without Docker

For development. Needs [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer. Data is kept in `data/`, separate from Docker's.

1. Create `.env` as above.
2. Build the UI:
   ```
   cd frontend
   npm install
   npm run build
   ```
3. Start the app from the repo root, then open http://localhost:8000:
   ```
   uv run --directory backend uvicorn app.main:create_app --factory --port 8000
   ```

While working on the UI, also run `npm run dev` in `frontend` and open the address it prints. API calls are forwarded to port 8000.

### Settings

All settings live in `.env`; see [.env.example](.env.example).

| Setting | Default | Meaning |
|---|---|---|
| `SMART_MODEL` | `anthropic/claude-opus-5.6` | Drafts guides and gives verdicts |
| `SMALL_MODEL` | `anthropic/claude-haiku-5.5` | Scans chunks of large documents |
| `VISION_MODEL` | `google/gemini-3.8-flash` | Reads pictures |
| `DIRECT_PATH_MAX_TOKENS` | `10000` | Size limit of the direct path. A starting guess, to be tuned by evaluation |
| `OPENROUTER_DATA_COLLECTION` | `deny` | Uses only providers that do not collect prompts |

## Evaluation results

### Reading pictures

Three vision models each read the 43 pictures of the [dataset](backend/evals/dataset/README.md) once, on 30 December 2026. OCR read them too.

| | OCR | Haiku 5.5 | Gemini 3.8 Flash | Muse Spark 1.3 |
|---|---|---|---|---|
| Labelled texts copied | 30 of 30 | 30 of 30 | 30 of 30 | 30 of 30 |
| Pictures without an answer in the first run | 0 | 7 | 0 | 0 |
| Median seconds per picture | not measured | 17 | 22 | 30 |
| Cost of all 43 pictures | free | $0.04 | $0.27 | $0.70 |

**The app uses Gemini 3.8 Flash.** The labelled texts are too easy to separate the models, so the choice comes from comparing the main disagreements with the pictures by eye:

- **Gemini** made the fewest mistakes on readable text. Its weakness is that it never says something is unreadable: in one blurry table it made up a row of tiny numbers.
- **Haiku** misread more, but said what it was unsure of in 13 pictures. Its seven missing answers were lost connections; asked again, all seven worked, and the table uses those answers.
- **Muse** changed readable text, such as "2 megabits" to "1 megabyte".

One run each cannot show small differences, and Opus 5.6 was not tested. Details and how to repeat it: [backend/evals/pictures](backend/evals/pictures/README.md).

### Judging

Not run yet.

## Code map

```
backend/app/
  contracts.py    Data shapes shared by all components
  llm.py          OpenRouter client: structured answers, images, typed errors
  config.py       Settings
  tokens.py       Rough size estimate
  storage.py      SQLite records and uploaded files
  runner.py       Runs one check: extract, judge, save
  main.py         HTTP API; also serves the built UI
  rules/          Component 1
  documents/      Component 2: reader.py (text), images.py (pictures)
  judging/        Component 3
frontend/src/
  api.ts          The only module that calls the backend
  api-types.ts    Generated from the backend; do not edit
  features/       rules, check (upload and history), report
docs/             Decisions and session briefs
ai-transcripts/   Exported AI conversations
```

### Component interfaces

`runner.py` and `main.py` call only these functions, so a component can change freely behind its own:

```python
rules.refine_rule(text, llm) -> RuleGuide
documents.extract_document(source, images_dir, document_id, filename, rules, llm) -> ParsedDocument
judging.judge_document(document, rules, images_dir, llm, settings, on_progress) -> Judgment
```

Each component also exports `IS_PLACEHOLDER`. Set it to `False` when the real logic is in; the UI then stops showing the sample-data banner for it.

## Develop

```
cd backend
uv run pytest
uv run ruff check .
uv run ruff format .
```

`npm run build` in `frontend` also checks types.

### Changing a contract

`contracts.py` is shared by all three components, so agree on a change before making it. Afterwards run `npm run types` in `frontend` and commit the result. A test fails if this is forgotten.

### Building the components

Each component has its own session and branch, and touches only its own folders. The contracts let them be built in any order or at the same time:

| Session | Branch | Owns |
|---|---|---|
| 1 Rules | `rules` | `backend/app/rules`, `backend/tests/rules`, `frontend/src/features/rules` |
| 2 Documents | `documents` | `backend/app/documents`, `backend/tests/documents` |
| 3 Judging | `judging` | `backend/app/judging`, `backend/tests/judging`, `frontend/src/features/report` |

To start one, open a session in this repo and say: `Read README.md and docs/sessions/1-rules.md, then build it.`

After all three are merged: evaluation set, then the Agent Skill, then final checks.

## Known limits

- On large documents, a violation the small LLM never flags is lost. The evaluation must report its recall separately.
- On large documents, a violation that appears only when distant sections are combined may be missed.
- Numbers read from pictures can be wrong. The report shows where the two readers disagree, but not a mistake that both make.
- EMF and WMF pictures can only be read when the app runs on Windows. Elsewhere, one of them stops every rule from passing.
- OCR reads Latin scripts, Chinese and Japanese. Other scripts come out as nonsense, so only the vision model covers them.
- Files embedded in the document, such as a spreadsheet, are not opened. Numbers that Word generates for headings and lists are not part of the text.
- Text is sent to OpenRouter and the model provider. Do not upload documents that may not leave your network.

## Before submitting

- [ ] All three components real, with no sample-data banner
- [ ] Evaluation results in this README
- [ ] Agent Skill tested in a fresh session
- [ ] All AI conversations exported to `ai-transcripts/` and scanned for keys and personal details
- [ ] A fresh clone builds and runs using only this README
- [ ] Repo switched to public
