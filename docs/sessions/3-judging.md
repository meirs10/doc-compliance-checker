# Session 3: judging logic

**Goal:** decide, for every approved rule, whether the document breaks it, with evidence. Missing a violation is the worst error; a false alarm is the second worst.

**You own:** `backend/app/judging`, `backend/tests/judging`, `frontend/src/features/report`

**Interface to keep:** `async judge_document(document, rules, images_dir, llm, settings, on_progress) -> Judgment`

## Build

1. **Path.** `document.token_count <= settings.direct_path_max_tokens` means `direct`; otherwise `chunked`.
2. **Direct path.** The smart LLM gets the whole document with block IDs, and one rule per call. Put the document first with `TextPart(..., cache=True)` and the rule last. The cache can be read only after the first response has started, so run one rule first and the rest in parallel.
3. **Chunked path.** The first pass is built: `chunks.py` splits the document, and `find_candidates` in `triage.py` returns the `RuleCandidates` for one rule. `verdict.py` turns them into calls to the smart LLM.
   - Split by section into overlapping chunks of about 12,000 tokens. Each chunk includes its heading path.
   - The small LLM checks every chunk against every rule and returns the IDs of blocks that might break it, even at low confidence.
   - Merge duplicates caused by the overlap and set `candidate_count`.
   - Look up the original blocks by ID and send them, with the surrounding text, to the smart LLM.
   - Judge all evidence for a rule together in one call. Rules carry no passage or document label.
   - What the smart LLM step must do with `RuleCandidates`:
     - Get a verdict for every ID in `candidate_ids`, and check in code that none is missing.
     - Read every `unscanned` chunk in full. If that fails too, the rule is `not_checked`.
     - Accept a finding in an unflagged block of a passage, and merge findings on the same block.
     - Always make the call, even with no candidates, and include all headings. Otherwise content the small LLM overlooked is reported as missing.
4. **Verdicts.** The smart LLM returns block ID, quote, explanation and a confidence from 0 to 100. From `PROBLEM_FROM` it becomes `confirmed`, from `POTENTIAL_FROM` `needs_review`, and below that `dismissed`.
5. **Validate quotes.** Normalize spaces, quotation marks and dashes, then look for the quote in its block. If it is not there, search the other blocks:
   - Found in exactly one: correct the block ID and keep the verdict.
   - Found in several or none: a confirmed finding becomes `needs_review` and says so. Never drop it: our own check must not hide a real violation.
   - `missing` findings have no quote, so they skip this step.
6. **Images.** The `image` block's text holds the OCR lines, the vision model's transcription and description, and where they disagree. Every reader that found the quote is saved in `quote_sources`. Spaces are ignored here, because OCR often drops them. A quote found only in the description needs review.
   - Not built: sending the original picture to the smart LLM. It would add cost to each rule and was not part of the evaluation.
   - `runner.py` stops every rule from passing when a picture is `not_checked`.

## Failures

Catch `LLMError` per rule and pass the reason to `RuleResult.from_findings(rule_id, findings, reason)`, which sets the right outcome. One failed rule must not stop the others.

Try a military-style document early. If the model refuses it, a different model may be needed for that role.

## Not now

Special handling for documents that produce very many candidates. The evaluation will show whether it is needed.

## Report

Findings that need attention come first, and lists longer than five start folded. Dismissed findings are folded under "Looked at and allowed".

## Done when

- Tests with a fake LLM cover both paths, missing content, a quote that does not match, and a failed or refused call.
- With a real key, "The maximum detection range is 50 km" is flagged, and dates and section numbers are not.
- The checks in `CLAUDE.md` pass.
