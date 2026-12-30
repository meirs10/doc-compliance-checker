# Doc Compliance Checker

Checks a Word document against rules written in plain English and shows every violation in the browser.

Example: the rule "The document must not reveal numeric performance figures" should flag "The maximum detection range is 50 km".

## Status

The app is complete and runs end to end in Docker with real models. No part returns sample data.

| Part | Folder | State | Brief |
|---|---|---|---|
| Rules handling | `backend/app/rules`, `frontend/src/features/rules` | Working, [evaluated](#rewriting-the-users-rules) | [1-rules](docs/sessions/1-rules.md) |
| DOCX handling, including images | `backend/app/documents` | Working, picture reading [evaluated](#reading-pictures) | [2-documents](docs/sessions/2-documents.md) |
| Judging logic | `backend/app/judging`, `frontend/src/features/report` | Working on both paths, [evaluated](#checking-documents). The judge reads the text taken from pictures, not the pictures themselves | [3-judging](docs/sessions/3-judging.md) |
| API, storage, LLM client, run handling, UI shell | `backend/app`, `frontend/src` | Working | |
| Evaluation dataset | `backend/evals/dataset` | 7 documents, 35 rules, 163 labelled violations | [dataset](backend/evals/dataset/README.md) |
| Agent Skill | `.claude/skills/check-document` | Working. In a first blind test, a fresh agent was given only the skill folder and a three-part document. It reported all 19 planted violations, two of them as potential problems, with two false alarms, both potential. Not yet tried on long documents or loaded by name in a fresh session | |

## Architecture

```mermaid
flowchart TD
    rule[Rule written by the user] --> refine[Rewrite rules<br/>LLM suggests clearer wording,<br/>all rules in one call]
    refine --> approve[User accepts, changes<br/>or keeps their own]
    file[DOCX file] --> extract[Extract blocks<br/>text, tables, chart data]
    extract --> images[Read images<br/>OCR and vision model,<br/>compared in code]
    approve --> size{Document size?}
    images --> size
    size -->|up to 15,000 tokens| whole[Whole document]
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
2. **Document.** The DOCX becomes an ordered list of blocks, each with an ID and its heading path. Each picture is read by OCR and, separately, by a vision model. Code compares the two, and both results become a block where the picture was.
3. **Path.** Size decides:
   - **Direct**, up to `DIRECT_PATH_MAX_TOKENS`: the smart LLM gets the whole document, one rule per call.
   - **Chunked**, above it: the small LLM reads every chunk in full and flags anything that might break a rule. The smart LLM judges what was flagged. See [Judging in detail](#judging-in-detail).
4. **Validation.** Code checks that each quote exists in the block it cites. If the quote is in exactly one other block, the location is corrected. Otherwise a confirmed finding becomes `needs_review`; it is never dropped. For a quote from a picture, the report names the readers that found it. If only the description contains it, it needs review too.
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

The first build downloads the OCR packages and can take a few minutes. Press Ctrl+C to stop. After changing `.env` or the code, run the same command again. Rules and past checks are kept in a Docker volume; `docker compose down --volumes` deletes them.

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
| `SMART_MODEL` | `google/gemini-helium` | Gives verdicts |
| `SMALL_MODEL` | `openai/gpt-6-luna` | Scans chunks of large documents |
| `VISION_MODEL` | `google/gemini-3.8-flash` | Reads pictures |
| `RULES_MODEL` | `anthropic/claude-sonnet-5.6` | Suggests a clearer wording for rules |
| `DIRECT_PATH_MAX_TOKENS` | `15000` | Size limit of the direct path. A starting guess, not measured yet |
| `OPENROUTER_DATA_COLLECTION` | `deny` | Uses only providers that do not collect prompts |

The four models were chosen by [evaluation](#evaluation). An older `.env` can still name other models, and it wins over these defaults.

## Agent Skill

The folder `.claude/skills/check-document` lets an AI agent check a document without this app. The agent itself is the judge, so no OpenRouter key is needed. Scripts read the DOCX file, look up every quote and decide the outcome: a rule passes only if there is an answer for every part of the document and every picture was looked at.

- **In this repo**, Claude Code finds the skill by itself. Ask, for example: `Check brochure.docx: it must not reveal numeric performance figures.`
- **Anywhere else**, copy the folder to where your agent looks for skills. For Claude Code that is `~/.claude/skills/`. The agent has to be able to run commands and look at pictures, and [uv](https://docs.astral.sh/uv/) must be installed.

The results are saved in `compliance-checks/` in the folder the agent works in. `report.md` is the report.

The skill contains copies of the DOCX reader, so that it works on its own. After changing one of the files listed in `backend/sync_skill.py`, run `uv run python sync_skill.py` in `backend`. A test fails if this is forgotten.

## Evaluation

Each model in the app was chosen by measuring it. All runs were made on 30 December 2026.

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

### Checking documents

Two evaluations chose the small and smart models, the chunk size and the cutoff for showing a finding. Both run the app's own prompts and code on the same labelled documents. Missing a violation is the worst error, so it is always compared first, then false alarms or extra work, then cost. These rules were written down before the first run.

#### Data

Seven real, public military documents from the US and UK, changed for testing: problems were planted, and the names, phone numbers, equipment data and pictures added for that are fictional. Each has 5 rules, which gives 35 checks: 28 broken rules and 7 clean ones.

- **Violations:** 163 labels in 134 places. A place is one block and one rule, so several labels on one block count once. 4 of the places are missing content.
- **Look-alikes:** 69 labels mark text that seems to break a rule but does not.
- **Debatable:** 14 labels are never scored.
- **Size:** 3 documents are under the 15,000-token limit and are judged whole. The other 4 go through the small LLM first.

The dataset, with its sources and licences, is in `backend/evals/dataset`. The evaluations use frozen copies, so they do not repeat the picture reading.

#### First pass: which small model and chunk size?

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

#### Final verdict: which smart model and cutoff?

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

#### How far to trust this

- **One run per setup.** Small differences mean nothing.
- **The verdict test is too easy to separate Helium and Sonnet.** Finding all 134 still allows a true rate of about 97%, or lower, because violations in one document are alike.
- **Real use will be somewhat worse.** The choices were made on the same documents that measured them, and the dataset's guides are cleaner than what a user would approve.
- **Not measured:** the 15,000-token limit, and Opus 5.6 for the verdict. The whole flow from a typed rule to the report was tried on one document only, see below.
- **One person's judgement** decided the labels.

#### Run it again

From `backend`. `run` calls the real LLMs and costs money; `score` only reads saved answers.

```
uv run python -m evals.scan.run --budget 6
uv run python -m evals.scan.score --misses
uv run python -m evals.verdict.run --budget 8
uv run python -m evals.verdict.score --mistakes
```

Setups with a file in `results/` are skipped; delete the file to run one again. Full results and scoring: [first pass](backend/evals/scan/README.md), [final verdict](backend/evals/verdict/README.md).

### The whole flow, on one document

One run in the Docker app: five rules typed as rough notes, every suggested wording accepted, and `satcom-operations.docx` uploaded (about 27,000 tokens, 4 pictures, long path). It took 81 seconds.

| Rule as typed | Expected | Result | Labelled places found | Other findings to review |
|---|---|---|---|---|
| No template text or placeholders left | Violated | Violated | 20 of 20 | 41, and 3 debatable |
| the contractor must never decide or approve anything for the government | Violated | Violated | 3 of 3 | 4, and 3 debatable |
| No dollar amounts | Violated | Violated | 6 of 6 | 0 |
| There must be a version history | Violated | Violated | 1 of 1 | 0 |
| no passwords or login details | Passed | Passed | none to find | 0 |

- **Nothing was missed**, including the places inside pictures.
- **The wording of a rule decides the false alarms.** 35 of the 41 are contract line numbers such as X001, where X stands for the year. The dataset's own guide allows them, but the typed rule does not say so. Adding "Contract line numbers such as X001 are allowed" to the wording is how a user would deal with this. That was not tried.
- **The verdict evaluation above used the dataset's guides**, which list such exceptions. Expect more false alarms with short rules.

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
    __init__.py     Chooses the path and runs every rule
    chunks.py       Splits the document and shows blocks as text
    triage.py       First pass: the small LLM flags blocks
    verdict.py      Final verdict: the smart LLM, thresholds, quote check
backend/evals/
  dataset/        Documents with labelled violations
  rules/          Compares models for rewriting rules
  pictures/       Compares models for reading pictures
  scan/           Compares small models and chunk sizes; calls the real LLMs
  verdict/        Compares smart models and cutoffs; calls the real LLMs
Dockerfile        Builds the UI and the API into one image
compose.yaml      Runs that image with .env and a data volume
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
rules.refine_rules(rules, llm) -> list[RuleGuide]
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

### Who owns what

The components were built in separate sessions, each on its own branch and in its own folders. All branches are merged into `main`. A later change to one component should still stay in its folders:

| Component | Owns |
|---|---|
| Rules | `backend/app/rules`, `backend/tests/rules`, `backend/evals/rules`, `frontend/src/features/rules` |
| Documents | `backend/app/documents`, `backend/tests/documents`, `backend/evals/pictures`, `backend/evals/dataset` |
| Judging | `backend/app/judging`, `backend/tests/judging`, `backend/evals/scan`, `backend/evals/verdict`, `frontend/src/features/report` |
| Agent Skill | `.claude/skills/check-document`, `backend/tests/skill` |

## Known limits

- On large documents, a violation the small LLM never flags is lost, unless it is next to a flagged block. In the evaluation it missed 1 of 93; expect more with vaguer rules.
- On large documents, a violation that appears only when distant sections are combined may be missed.
- Numbers read from pictures can be wrong. The report shows where the two readers disagree, but not a mistake that both make.
- EMF and WMF pictures can only be read when the app runs on Windows without Docker. In Docker, one of them stops every rule from passing.
- OCR reads Latin scripts, Chinese and Japanese. Other scripts come out as nonsense, so only the vision model covers them.
- Files embedded in the document, such as a spreadsheet, are not opened. Numbers that Word generates for headings and lists are not part of the text.
- The Agent Skill can prove that the agent gave an answer for every part, not that it read carefully.
- Text is sent to OpenRouter and the model provider, or with the Agent Skill to the provider of the agent. Do not upload documents that may not leave your network.
- The judge does not see the pictures, only what OCR and the vision model read in them.
- A short rule without its exceptions can bring many false alarms.

## Before submitting

- [x] All three components real, with no sample-data banner
- [x] Evaluation results in this README
- [ ] Agent Skill tested in a fresh session
- [ ] All AI conversations exported to `ai-transcripts/` and scanned for keys and personal details
- [ ] A fresh clone builds and runs using only this README
- [ ] Repo switched to public
