# Doc Compliance Checker

Checks a Word document against rules written in plain English and shows every violation in the browser.

Example: the rule "The document must not reveal numeric performance figures" should flag "The maximum detection range is 50 km".

## Status

The app runs end to end, but two components still return labelled sample data. Documents are read for real, but not judged yet.

| Component | Folder | State | Brief |
|---|---|---|---|
| Rules handling | `backend/app/rules`, `frontend/src/features/rules` | Placeholder | [1-rules](docs/sessions/1-rules.md) |
| DOCX handling, including images | `backend/app/documents` | Built and unit tested; not yet tried on a real document or with a real vision model | [2-documents](docs/sessions/2-documents.md) |
| Judging logic | `backend/app/judging`, `frontend/src/features/report` | Placeholder | [3-judging](docs/sessions/3-judging.md) |
| API, storage, LLM client, run handling, UI shell | `backend/app`, `frontend/src` | Working; LLM client not yet tried with a real key | |
| Agent Skill | `.claude/skills/check-document` | Working. In a first blind test, a fresh agent was given only the skill folder and a three-part document. It reported all 19 planted violations, two of them as potential problems, with two false alarms, both potential. Not yet tried on long documents or loaded by name in a fresh session | |
| Evaluation | not created | Planned, after the three components | |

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

Needs [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer.

1. Copy `.env.example` to `.env` and set `OPENROUTER_API_KEY`. The placeholders work without a key.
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
| `VISION_MODEL` | `anthropic/claude-opus-5.6` | Reads pictures |
| `DIRECT_PATH_MAX_TOKENS` | `10000` | Size limit of the direct path. A starting guess, to be tuned by evaluation |
| `OPENROUTER_DATA_COLLECTION` | `deny` | Uses only providers that do not collect prompts |

## Agent Skill

The folder `.claude/skills/check-document` lets an AI agent check a document without this app. The agent itself is the judge, so no OpenRouter key is needed. Scripts read the DOCX file, look up every quote and decide the outcome: a rule passes only if there is an answer for every part of the document and every picture was looked at.

- **In this repo**, Claude Code finds the skill by itself. Ask, for example: `Check brochure.docx: it must not reveal numeric performance figures.`
- **Anywhere else**, copy the folder to where your agent looks for skills. For Claude Code that is `~/.claude/skills/`. The agent has to be able to run commands and look at pictures, and [uv](https://docs.astral.sh/uv/) must be installed.

The results are saved in `compliance-checks/` in the folder the agent works in. `report.md` is the report.

The skill contains copies of the DOCX reader, so that it works on its own. After changing one of the files listed in `backend/sync_skill.py`, run `uv run python sync_skill.py` in `backend`. A test fails if this is forgotten.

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
.claude/skills/   Agent Skill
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
- EMF and WMF pictures cannot be read. One of them stops every rule from passing.
- OCR reads Latin scripts, Chinese and Japanese. Other scripts come out as nonsense, so only the vision model covers them.
- Files embedded in the document, such as a spreadsheet, are not opened. Numbers that Word generates for headings and lists are not part of the text.
- The Agent Skill can prove that the agent gave an answer for every part, not that it read carefully.
- Text is sent to OpenRouter and the model provider, or with the Agent Skill to the provider of the agent. Do not upload documents that may not leave your network.

## Before submitting

- [ ] All three components real, with no sample-data banner
- [ ] Evaluation results in this README
- [ ] Agent Skill tested in a fresh session
- [ ] All AI conversations exported to `ai-transcripts/` and scanned for keys and personal details
- [ ] A fresh clone builds and runs using only this README
- [ ] Repo switched to public
