# Doc Compliance Checker

Checks a Word document against rules written in plain English and shows every violation in the browser.

Example: the rule "The document must not reveal numeric performance figures" should flag "The maximum detection range is 50 km".

## Status

The app runs end to end. Rules handling is real; the other two components still return labelled sample data. No real document is checked yet.

| Component | Folder | State | Brief |
|---|---|---|---|
| Rules handling | `backend/app/rules`, `frontend/src/features/rules` | Working, tried with a real key | [1-rules](docs/sessions/1-rules.md) |
| DOCX handling, including images | `backend/app/documents` | Placeholder | [2-documents](docs/sessions/2-documents.md) |
| Judging logic | `backend/app/judging`, `frontend/src/features/report` | Placeholder | [3-judging](docs/sessions/3-judging.md) |
| API, storage, LLM client, run handling, UI shell | `backend/app`, `frontend/src` | Working | |
| Evaluation | `backend/evals` | Rule rewriting done, see [Evaluation](#evaluation). Document checks planned | |
| Agent Skill | not created | Planned, after the three components | |

## Architecture

```mermaid
flowchart TD
    rule[Rule written by the user] --> refine[Rewrite rules<br/>LLM suggests clearer wording,<br/>all rules in one call]
    refine --> approve[User accepts, changes<br/>or keeps their own]
    file[DOCX file] --> extract[Extract blocks<br/>text, tables, chart data]
    extract --> images[Read images<br/>vision model]
    approve --> size{Document size?}
    images --> size
    size -->|up to 10,000 tokens| whole[Whole document]
    size -->|larger| split[Split into overlapping chunks]
    split --> small[Small LLM reads every chunk]
    small --> candidates[All candidates,<br/>even at low confidence]
    whole --> smart[Smart LLM<br/>final verdict per rule]
    candidates --> smart
    smart -->|finding with a quote| validate[Validate quotes<br/>no clear match: needs review]
    smart -->|something is missing,<br/>no quote to check| report[Report]
    validate --> report

    classDef llm fill:#d5f2e8,stroke:#0f6e56,color:#04342c
    class refine,images,small,smart llm
```

Green steps use an LLM. Everything else is plain code or a user action.

### How a check works

1. **Rules.** People type rules as quick notes or requests. One LLM call rewrites all of them as clear rules. For each rule the user accepts the suggestion, changes it, or keeps their own wording. Both judging LLMs then use the approved wording.
2. **Document.** The DOCX becomes an ordered list of blocks, each with an ID and its heading path. Pictures are read once by a vision model and become blocks too.
3. **Path.** Size decides:
   - **Direct**, up to `DIRECT_PATH_MAX_TOKENS`: the smart LLM gets the whole document, one rule per call.
   - **Chunked**, above it: the small LLM reads every chunk in full and flags anything that might break a rule. The smart LLM judges those candidates.
4. **Validation.** Code checks that each quote exists in the block it cites. If the quote is in exactly one other block, the location is corrected. Otherwise the finding is marked `needs_review`, never dropped.
5. **Report.** One result per rule, with findings highlighted in the document.

### Rules that must always hold

- **A failed check is never a pass.** If any call for a rule fails or is refused, the rule is `not_checked`, or `violated` if a violation was already confirmed. `RuleResult` enforces this.
- **Nothing is skipped silently.** Content that cannot be read becomes a warning in the report.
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
| `SMART_MODEL` | `anthropic/claude-opus-5.6` | Gives verdicts |
| `SMALL_MODEL` | `anthropic/claude-haiku-5.5` | Scans chunks of large documents |
| `VISION_MODEL` | `anthropic/claude-opus-5.6` | Reads pictures |
| `RULES_MODEL` | `anthropic/claude-sonnet-5.6` | Suggests a clearer wording for rules. Chosen by [evaluation](#evaluation) |
| `DIRECT_PATH_MAX_TOKENS` | `10000` | Size limit of the direct path. A starting guess, to be tuned by evaluation |
| `OPENROUTER_DATA_COLLECTION` | `deny` | Uses only providers that do not collect prompts |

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
  documents/      Component 2
  judging/        Component 3
backend/evals/    Evaluations: test sets, scripts and results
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
rules.refine_rules(rules, llm) -> list[RuleGuide]
documents.extract_document(source, images_dir, document_id, filename, llm) -> ParsedDocument
judging.judge_document(document, rules, images_dir, llm, settings, on_progress) -> Judgment
```

Each component also exports `IS_PLACEHOLDER`. Set it to `False` when the real logic is in; the UI then stops showing the sample-data banner for it.

## Evaluation

### Rewriting the user's rules

**Question.** Which model should rewrite the rules, and should it get all rules in one call or one rule per call?

**Test set.** [rules.md](backend/evals/rules/rules.md) has 90 rules from 19 invented people, such as a procurement manager, a PhD student and a food importer. They are typed the way people type: as requests or questions, with typos, or vague ("allergens!!"). The LLM gets only the rules, never a document.

**Method.** Four models rewrote all 90 rules in both ways, with the same instructions. With one rule per call, the person's other rules were included as background. Claude (Opus 5.6) then read each rewrite next to the original and marked it by hand. A rewrite is good if it reads as a clear rule and keeps the meaning: nothing lost, nothing added.

| Model | Rules per call | Good rewrites | Meaning changed | Demand added | Unclear | Broken or missing | Typical wait | Cost per user |
|---|---|---|---|---|---|---|---|---|
| **Sonnet 5.6** | **All** | **90 of 90** | 0 | 0 | 0 | 0 | 3 s | $0.0050 |
| Sonnet 5.6 | One | 88 of 90 | 0 | 2 | 0 | 0 | 13 s | $0.0112 |
| GPT-6 Luna | All | 84 of 90 | 1 | 1 | 4 | 0 | 3 s | $0.0002 |
| GPT-6 Luna | One | 87 of 90 | 0 | 0 | 3 | 0 | 16 s | $0.0005 |
| Haiku 5.5 | All | 84 of 90 | 3 | 2 | 1 | 0 | 3 s | $0.0002 |
| Haiku 5.5 | One | 74 of 90 | 6 | 9 | 1 | 0 | 8 s | $0.0005 |
| GLM 5.3 Flash | All | 81 of 90 | 0 | 0 | 1 | 8 | 2 s | $0.0002 |
| GLM 5.3 Flash | One | 81 of 90 | 2 | 1 | 0 | 6 | 9 s | $0.0006 |

**Decision: Sonnet 5.6, all rules in one call.** It was the only combination with no problems, and it costs half a cent per user. One call was also faster for every model, at about half the cost or less. GLM was ruled out because it sometimes did not return one rewrite per rule: 8 of 76 lists failed over four runs.

**Limits.**
- The marks come from one run and one judge, which is itself a Claude model. Small differences, such as 84 against 87, may be chance.
- Model names were hidden in the first pass. A second pass added six marks when the names behind them were already known.
- The rules are invented, not collected from real users.
- Waiting times are rough, because many calls ran at the same time.

Every rewrite with its mark is in [results.html](backend/evals/rules/results.html); download it and open it in a browser. To run the models again (about $0.35), use `uv run python -m evals.rules.run` in `backend`. This replaces `results.json`. The marks and `results.html` were made by hand and do not update.

### Checking documents

Planned, after the three components.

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

After all three are merged: evaluation of document checks, then the Agent Skill, then final checks.

## Known limits

- On large documents, a violation the small LLM never flags is lost. The evaluation must report its recall separately.
- On large documents, a violation that appears only when distant sections are combined may be missed.
- Numbers read from pictures can be wrong.
- Text is sent to OpenRouter and the model provider. Do not upload documents that may not leave your network.

## Before submitting

- [ ] All three components real, with no sample-data banner
- [ ] Evaluation results in this README
- [ ] Agent Skill tested in a fresh session
- [ ] All AI conversations exported to `ai-transcripts/` and scanned for keys and personal details
- [ ] A fresh clone builds and runs using only this README
- [ ] Repo switched to public
