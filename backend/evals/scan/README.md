# Evaluation of the first pass

Which small model and chunk size should scan large documents? Six setups: Haiku 5.5, GPT-6 Luna and GLM 5.3 Flash, each with chunks of 6,000 and 12,000 tokens. One run each. The prompt is the app's own and is not compared here.

Run on 30 December 2026. All six setups cost $0.86 together, and no chunk failed.

| Setup | Violations found | Blocks flagged | Must-have passages found | Cost | Time |
|---|---|---|---|---|---|
| GPT-6 Luna, 6k | 92 of 93 | 1.9% | 2 of 3 | $0.15 | 111 s |
| GPT-6 Luna, 12k | 92 of 93 | 2.0% | 2 of 3 | $0.13 | 54 s |
| Haiku 5.5, 12k | 92 of 93 | 2.5% | 1 of 3 | $0.18 | 56 s |
| Haiku 5.5, 6k | 93 of 93 | 3.1% | 3 of 3 | $0.21 | 120 s |
| GLM 5.3 Flash, 6k | 88 of 93 | 1.9% | 1 of 3 | $0.11 | 99 s |
| GLM 5.3 Flash, 12k | 81 of 93 | 1.8% | 2 of 3 | $0.10 | 40 s |

- **GLM is out:** it misses 5 and 12 violations, more than the margin for a tie.
- **Luna and Haiku tie on violations**, at both chunk sizes. By the rule below, Luna with 6k wins because it flags the fewest blocks, but its lead over Luna with 12k is far too small to mean anything.
- **Chunk size made no clear difference** for Luna or Haiku.
- **Chosen for the app: Luna with 12k.** It ties with 6k and takes half the time.

## Data

The four documents of `evals/dataset` that are above the 15,000-token limit of the direct path, with 5 rules each. They hold 93 places where a rule is broken. A place is one block and one rule, so several labels on one block count once. Two more violations are missing content, which has no block to flag, so they are not scored.

- `documents/*.json` are frozen copies, made by `prepare.py` with the app's DOCX reader. It needs `app/documents`, `evals/dataset` and `evals/pictures`, which are on the `documents` branch.
- Pictures have the text they get in the app: the saved answers of Gemini 3.8 Flash and OCR from `evals/pictures`, joined by the app's own code. Every setup reads the same words.

## Scoring

Fixed before the first run:

1. **Violations found.** Differences of up to 3 are a tie, because repeats of one setup differed by that much in an earlier trial.
2. **Blocks flagged**, among setups that tie. This is what the smart LLM has to judge.
3. **Cost.**

A chunk that failed counts as not flagged. In the app the smart LLM would read it, but here that would hide a small model that often fails. Also shown: look-alikes flagged (allowed text, harmless but extra work), and must-have passages found (the text that fulfils a "must contain" rule).

## Run it

From `backend`:

```
uv run python -m evals.scan.run --smoke
uv run python -m evals.scan.run --budget 6
uv run python -m evals.scan.score --misses
```

`run` calls the real LLMs, saves each setup to `results/` and skips those already saved. At the budget it stops. Delete a file to run its setup again.

## Limits

- One run each shows only large differences.
- All documents are used for choosing, so the winner's score is slightly flattering.
- The guides come with the dataset and are cleaner than what a user would approve.
- Every model gets 16,000 tokens per answer, more than the app's 4,000. Check `longest` before choosing a setup, and raise the app's limit if needed.
