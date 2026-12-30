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
   - `passage` rules: judge the candidates. `document` rules: collect the evidence from all chunks, then judge it together in one call.
4. **Verdicts.** The smart LLM returns block ID, quote, explanation and whether it is sure. Sure becomes `confirmed`, unsure becomes `needs_review`, and a rejected candidate becomes `dismissed`.
5. **Validate quotes.** Normalize spaces (OCR often drops them), quotation marks and dashes, then look for the quote in its block. If it is not there, set the finding to `needs_review` and say so. Never drop it: our own check must not hide a real violation.
6. **Images.** `ParsedDocument.images` holds each picture's `reading`: the OCR lines, the vision model's transcription and description, and where they disagree. The `image` block's text contains all of it for the judge.
   - Look for a quote in each of the three and save every match in `quote_sources`. A match in the description alone needs review; the contract rejects it as `confirmed`.
   - Send the original picture from `images_dir` along with its text when there is a finding in its block, when the readers disagree, or when it was only partly checked. A picture with status `not_checked` cannot be sent.
   - `runner.py` already stops every rule from passing when a picture is `not_checked`.
   - An `image` block's text has several lines. The report needs `white-space: pre-wrap` to show them.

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

- Tests with a fake LLM cover both paths, both scopes, a quote that does not match, and a failed or refused call.
- With a real key, "The maximum detection range is 50 km" is flagged, and dates and section numbers are not.
- The checks in `CLAUDE.md` pass.
