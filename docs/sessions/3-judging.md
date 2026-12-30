# Session 3: judging logic

**Goal:** decide, for every approved rule, whether the document breaks it, with evidence. Missing a violation is the worst error; a false alarm is the second worst.

**You own:** `backend/app/judging`, `backend/tests/judging`, `frontend/src/features/report`

**Interface to keep:** `async judge_document(document, rules, images_dir, llm, settings, on_progress) -> Judgment`

## Build

1. **Path.** `document.token_count <= settings.direct_path_max_tokens` means `direct`; otherwise `chunked`.
2. **Direct path.** The smart LLM gets the whole document with block IDs, and one rule per call. Put the document first with `TextPart(..., cache=True)` and the rule last. The cache can be read only after the first response has started, so run one rule first and the rest in parallel.
3. **Chunked path.**
   - Split by section into overlapping chunks of about 3,000 tokens. Each chunk includes its heading path.
   - The small LLM checks every chunk against every rule and returns the IDs of blocks that might break it, even at low confidence.
   - Merge duplicates caused by the overlap and set `candidate_count`.
   - Look up the original blocks by ID and send them, with the surrounding text, to the smart LLM.
   - Rules carry no label for how they can be broken. "Must include a version history" is broken by something missing, so a rule must not pass only because no block was flagged.
4. **Verdicts.** The smart LLM returns block ID, quote, explanation and whether it is sure. Sure becomes `confirmed`, unsure becomes `needs_review`, and a rejected candidate becomes `dismissed`.
5. **Validate quotes.** Normalize spaces, quotation marks and dashes, then look for the quote in its block. If it is not there, search the other blocks:
   - Found in exactly one: correct the block ID and keep the verdict.
   - Found in several or none: set the finding to `needs_review` and say so. Never drop it: our own check must not hide a real violation.
   - `missing` findings have no quote, so they skip this step.
6. **Images.** For a finding in an `image` block, send the original picture from `images_dir` along with its text, because code cannot confirm what a picture shows.

## Failures

Catch `LLMError` per rule and pass the reason to `RuleResult.from_findings(rule_id, findings, reason)`, which sets the right outcome. One failed rule must not stop the others.

Try a military-style document early. If the model refuses it, a different model may be needed for that role.

## Not now

Special handling for documents that produce very many candidates. The evaluation will show whether it is needed.

## Report

Extend `features/report` as needed, for example filtering by outcome and showing dismissed findings collapsed.

## Until session 2 is merged

`extract_document` returns a small sample document. Build your own `ParsedDocument` objects in tests, including one above the size limit. To try the chunked path in the app, set `DIRECT_PATH_MAX_TOKENS=1`.

## Done when

- Tests with a fake LLM cover both paths, a rule broken by something missing, a quote that does not match, a quote cited to the wrong block, and a failed or refused call.
- With a real key, "The maximum detection range is 50 km" is flagged, and dates and section numbers are not.
- The checks in `CLAUDE.md` pass.
