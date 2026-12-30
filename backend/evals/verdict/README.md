# Evaluation of the final verdict

Which model should give the verdict, and from which confidence should a potential problem be shown: 10 or 40?

## Result

First run, 30 December 2026. Cost $2.60. There are 134 violations.

| Model | Shown from 10 | Shown from 40 | False alarms from 10 | False alarms from 40 | Failed checks | Cost | Seconds per check |
|---|---|---|---|---|---|---|---|
| Gemini Helium | 134 | 134 | 25 | 17 | 0 | $1.15 | 12 |
| Sonnet 5.6 | 134 | 133 | 49 | 25 | 0 | $1.40 | 7 |
| GLM 5.3 Flash | 103 | 103 | 22 | 10 | 2 | $0.05 | 2 |

- **By the rules below, Helium with 40 wins.** It ties with Sonnet on violations and has fewer false alarms: clear from 10 (chance below 0.1%), not clear from 40 (10%), where cost decides.
- **The cutoff of 40 hides nothing for Helium.** Its least certain real violation got 55.
- **GLM is out.** 23 of its 31 lost violations are in the two checks that failed, but it also missed 8 in checks that finished.
- **The test is too easy to separate Helium and Sonnet.** Both are at the top of the scale. Opus was not tested.

## Data

The seven documents of `evals/dataset`, with 5 rules each: 35 checks per model.

- **Read whole:** the three documents up to 15,000 tokens.
- **Read as candidates:** the four larger ones. The model gets the passages that GPT-6 Luna flagged with 12k chunks, from the saved results of `evals/scan`.
- `documents/*.json` are frozen by `prepare.py`. Pictures have the text they get in the app.
- The rules use the finished guides of the dataset.

## Keeping it fair

- Every model gets the same prompt, input, effort (medium) and answer limit, built by the app's own code.
- The labels existed before this suite, and were not changed for it.
- Nothing here was tuned on these documents before the first run.
- Debatable places are never scored. A failed check counts its violations as lost, so refusing does not help.
- A place is one block and one rule. Several labels or reports on one block count once.
- The cutoffs are applied to saved answers, so 10 and 40 are compared on the same answers.
- `score --unlabelled` pools reported places without a label and hides which model reported them, so that they can be reviewed blind.

## How to decide

Fixed before the first run. Stop at the first clear difference.

1. **Violations shown to the user.** A gap is clear if chance explains it less than 5% of the time (sign test on the violations that only one of the two found).
2. **False alarms shown.**
3. **Cost.**

Cutoff: 40 is chosen only if it hides no violation that 10 shows, for the chosen model. Otherwise 10, because a miss is the worst error.

## Run it

From `backend`:

```
uv run python -m evals.verdict.run --estimate
uv run python -m evals.verdict.run --smoke
uv run python -m evals.verdict.run --budget 8
uv run python -m evals.verdict.score --mistakes --unlabelled
```

`run` calls the real LLMs and skips models that already have a file in `results/`. Tests for the scoring are in `tests/judging/test_verdict_eval.py`.

## Limits

- One run per model. Only large gaps mean anything.
- Violations in one document are alike, so the real uncertainty is larger than the numbers say.
- Only 4 checks have missing content.
- The cutoff is chosen and measured on the same documents, so its score is slightly flattering.
- One person's judgement decided the labels.
