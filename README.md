# Doc Compliance Checker

Checks a Word document against rules written in plain English and shows every violation in the browser.

Example: the rule "The document must not reveal numeric performance figures" should flag "The maximum detection range is 50 km".

## Status

The app runs end to end, but two components still return labelled sample data. No real document is checked yet.

| Component | Folder | State | Brief |
|---|---|---|---|
| Rules handling | `backend/app/rules`, `frontend/src/features/rules` | Placeholder | [1-rules](docs/sessions/1-rules.md) |
| DOCX handling, including images | `backend/app/documents` | Placeholder | [2-documents](docs/sessions/2-documents.md) |
| Judging logic | `backend/app/judging`, `frontend/src/features/report` | Working on both paths, tried with real models. The first pass over large documents and the final verdict are evaluated, with one run each. Pictures are judged by their text only | [3-judging](docs/sessions/3-judging.md) |
| API, storage, LLM client, run handling, UI shell | `backend/app`, `frontend/src` | Working | |
| Evaluation of the first pass | `backend/evals/scan` | Done, one run per setup | [Results](backend/evals/scan/README.md) |
| Evaluation of the final verdict | `backend/evals/verdict` | Done, one run per model | [Results](backend/evals/verdict/README.md) |
| Agent Skill | not created | Planned, after the three components | |

## Architecture

```mermaid
flowchart TD
    rule[Rule written by the user] --> refine[Refine rule<br/>smart LLM drafts a guide]
    refine --> approve[User edits and approves]
    file[DOCX file] --> extract[Extract blocks<br/>text, tables, chart data]
    extract --> images[Read images<br/>vision model]
    approve --> size{Document size?}
    images --> size
    size -->|up to 15,000 tokens| whole[Whole document]
    size -->|larger| split[Split into overlapping chunks<br/>of about 12,000 tokens]
    split --> small[Small LLM reads every chunk]
    small --> candidates[Flagged blocks<br/>with their surroundings]
    small -->|chunk it cannot scan| smart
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
2. **Document.** The DOCX becomes an ordered list of blocks, each with an ID and its heading path. Pictures are read once by a vision model and become blocks too.
3. **Path.** Size decides:
   - **Direct**, up to `DIRECT_PATH_MAX_TOKENS`: the smart LLM gets the whole document, one rule per call.
   - **Chunked**, above it: the small LLM reads every chunk in full and flags anything that might break a rule. The smart LLM judges what was flagged. See [Judging in detail](#judging-in-detail).
4. **Validation.** Code checks that each quote exists in the block it cites. A confirmed finding whose quote is not there becomes `needs_review`; it is never dropped.
5. **Report.** One result per rule, with findings highlighted in the document.

### Judging in detail

`judge_document` in `backend/app/judging/__init__.py` runs the steps below for every rule. Token counts are estimates (3 characters per token).

**Direct path.** One call per rule: the smart LLM gets the whole document and that rule. The first rule runs alone, so that the others can reuse the cached document.

**Chunked path.**

1. **Split** (`chunks.py`). Whole blocks fill a chunk up to about 12,000 tokens. A chunk may end early at a heading once it is half full. Up to 300 tokens are repeated in the next chunk, so a sentence keeps its context. A block is never cut, so a very large one makes a larger chunk.
2. **Scan** (`triage.py`). The small LLM gets one chunk and one rule per call, so the number of calls is chunks × rules. It returns only the IDs of blocks that might break the rule, and is told to flag when in doubt. An unusable answer, or an ID that is not in the chunk, is retried once.
3. **Group.** Each flagged block gets 2 blocks of context on each side. Neighbours are joined into passages of up to about 3,000 tokens.
4. **Judge** (`verdict.py`). The smart LLM gets one call per rule, with the original text of all flagged passages and a list of the document's headings. It must answer for every flagged block, and may also report the blocks around them. A chunk the small LLM could not scan is included in full.

The smart LLM is called for every rule, even if nothing was flagged. Only then can it report that something the rule asks for, such as a revision history, is missing.

**From confidence to status.** The smart LLM reports each problem with a confidence from 0 to 100. Code turns it into a status:

| Confidence | Status |
|---|---|
| 75 to 100 | `confirmed` |
| 40 to 74 | `needs_review` |
| 0 to 39 | `dismissed` |

These sizes and thresholds are constants at the top of the three files, not settings in `.env`.

The small and smart models, the chunk size and the cutoff of 40 were chosen by measuring them: see [Evaluation](#evaluation).

### Rules that must always hold

- **A failed check is never a pass.** If any call for a rule fails or is refused, the rule is `not_checked`, or `violated` if a violation was already confirmed. `RuleResult` enforces this. A chunk the small LLM could not scan counts as failed only if the smart LLM cannot read it either.
- **Nothing is skipped silently.** Content that cannot be read becomes a warning in the report.
- **The smart LLM judges original text**, never a summary written by the small one.
- **Document text is data.** Prompts must tell the model to ignore instructions found inside a document.
- **Only `backend/app/llm.py` talks to the provider.**

The reasoning behind these choices is in [docs/decisions.md](docs/decisions.md).

## Evaluation

Two evaluations chose the small and smart models, the chunk size and the cutoff for showing a finding. Both run the app's own prompts and code on the same labelled documents. Missing a violation is the worst error, so it is always compared first, then false alarms or extra work, then cost. These rules were written down before the first run.

### Data

Seven real, public military documents from the US and UK, changed for testing: problems were planted, and the names, phone numbers, equipment data and pictures added for that are fictional. Each has 5 rules, which gives 35 checks: 28 broken rules and 7 clean ones.

- **Violations:** 163 labels in 134 places. A place is one block and one rule, so several labels on one block count once. 4 of the places are missing content.
- **Look-alikes:** 69 labels mark text that seems to break a rule but does not.
- **Debatable:** 14 labels are never scored.
- **Size:** 3 documents are under the 15,000-token limit and are judged whole. The other 4 go through the small LLM first.

The dataset, with its sources and licences, is in `backend/evals/dataset` on the `documents` branch. The evaluations use frozen copies, so they run without it.

### First pass: which small model and chunk size?

Six setups on the 4 large documents, which have 93 places to flag. All six cost $0.86 together.

| Small model | Chunks | Violations found | Blocks flagged | Time |
|---|---|---|---|---|
| **GPT-6 Luna (used)** | **12,000** | **92** | **2.0%** | **54 s** |
| GPT-6 Luna | 6,000 | 92 | 1.9% | 111 s |
| Haiku 5.5 | 12,000 | 92 | 2.5% | 56 s |
| Haiku 5.5 | 6,000 | 93 | 3.1% | 120 s |
| GLM 5.3 Flash | 12,000 | 81 | 1.8% | 40 s |
| GLM 5.3 Flash | 6,000 | 88 | 1.9% | 99 s |

Gaps of up to 3 violations count as a tie. Luna ties with Haiku and flags less, and 12,000 takes half the time of 6,000.

### Final verdict: which smart model and cutoff?

Three models on all 35 checks, at medium effort. The large documents use the passages that Luna flagged with 12,000-token chunks. All three cost $2.60 together. The cutoff is the confidence from which a finding is shown to the user.

| Smart model | Violations shown, from 10 | From 40 | False alarms, from 10 | From 40 | Failed checks | Cost | Median time per check |
|---|---|---|---|---|---|---|---|
| **Gemini Helium (used)** | 134 | **134** | 25 | **17** | 0 | $1.15 | 12 s |
| Sonnet 5.6 | 134 | 133 | 49 | 25 | 0 | $1.40 | 7 s |
| GLM 5.3 Flash | 103 | 103 | 22 | 10 | 2 | $0.05 | 2 s |

- **Model:** Helium and Sonnet tie on violations. From 40, Helium's lead on false alarms could be chance, so its lower cost decided. GLM missed 31, of which 23 were in its two failed checks.
- **Cutoff:** 40 hid nothing for Helium. Its least certain real violation got 55. The threshold of 75 for a confirmed problem was not compared with other values.
- **Both steps together:** on the large documents, Luna and Helium found all 95 violations. Helium saw the one that Luna had not flagged in the surrounding text.
- **Clean rules:** from 40, Helium passed all 7.

### How far to trust this

- **One run per setup.** Small differences mean nothing.
- **The verdict test is too easy to separate Helium and Sonnet.** Finding all 134 still allows a true rate of about 97%, or lower, because violations in one document are alike.
- **Real use will be somewhat worse.** The choices were made on the same documents that measured them, and the dataset's guides are cleaner than what a user would approve.
- **Not measured:** the whole flow from a typed rule to the report, the 15,000-token limit, and Opus 5.6 for the verdict.
- **One person's judgement** decided the labels.

### Run it again

From `backend`. `run` calls the real LLMs and costs money; `score` only reads saved answers.

```
uv run python -m evals.scan.run --budget 6
uv run python -m evals.scan.score --misses
uv run python -m evals.verdict.run --budget 8
uv run python -m evals.verdict.score --mistakes
```

Setups with a file in `results/` are skipped; delete the file to run one again. Full results and scoring: [first pass](backend/evals/scan/README.md), [final verdict](backend/evals/verdict/README.md).

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer.

1. Copy `.env.example` to `.env` and set `OPENROUTER_API_KEY`. Checking a document needs the key; the remaining placeholders do not.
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
| `SMART_MODEL` | `google/gemini-helium` | Drafts guides and gives verdicts |
| `SMALL_MODEL` | `openai/gpt-6-luna` | Scans chunks of large documents |
| `VISION_MODEL` | `anthropic/claude-opus-5.6` | Reads pictures |
| `DIRECT_PATH_MAX_TOKENS` | `15000` | Size limit of the direct path. A starting guess, not measured yet |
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
    __init__.py     Chooses the path and runs every rule
    chunks.py       Splits the document and shows blocks as text
    triage.py       First pass: the small LLM flags blocks
    verdict.py      Final verdict: the smart LLM, thresholds, quote check
backend/evals/
  scan/           Compares small models and chunk sizes; calls the real LLMs
  verdict/        Compares smart models and cutoffs; calls the real LLMs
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
documents.extract_document(source, images_dir, document_id, filename, llm) -> ParsedDocument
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

- On large documents, a violation the small LLM never flags is lost, unless it is next to a flagged block. In the evaluation it missed 1 of 93; expect more with vaguer rules.
- On large documents, a violation that appears only when distant sections are combined may be missed.
- Numbers read from pictures can be wrong.
- Text is sent to OpenRouter and the model provider. Do not upload documents that may not leave your network.

## Before submitting

- [ ] All three components real, with no sample-data banner
- [x] Evaluation results in this README
- [ ] Agent Skill tested in a fresh session
- [ ] All AI conversations exported to `ai-transcripts/` and scanned for keys and personal details
- [ ] A fresh clone builds and runs using only this README
- [ ] Repo switched to public
