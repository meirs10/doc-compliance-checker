# What I would do with more time

The evaluations were enough to rule out weak models. They were too small to separate the good ones, and some settings were never tested. This is what I would do next, starting with the most important.

## 1. Evaluate the 15,000-token limit

`DIRECT_PATH_MAX_TOKENS` decides which pipeline a document takes: up to 15,000 tokens the smart LLM reads it whole, above that the small LLM scans chunks first. **I picked 15,000 by judgement, because I did not have time to evaluate it.** The reason for a low limit is in [decisions.md](decisions.md), but no result supports this exact number.

The evaluations do not answer the question either. Each document was judged only on the path that the limit gave it, and none is close to the limit: the nearest have about 10,700 and 18,800 tokens before picture text is added.

I would run the same documents through both paths, at sizes from about 5,000 to 60,000 tokens, and compare violations found, false alarms, cost and time. The limit belongs where the direct path starts to miss more than the chunked one.

## 2. More data

The [dataset](../backend/evals/dataset/README.md) has 7 documents, 35 rules and 163 labelled violations. All the documents are military, and one person's judgement decided the labels. I would add:

- **Harder cases.** The two best verdict models both reported all 134 violations at some confidence, so the test could not separate them.
- **More kinds of documents**, such as contracts, brochures and reports, with more sizes around the limit.
- **More rules about missing content.** Only 4 of the 35 checks have any.
- **A second person's labels**, to see where people disagree.
- **Documents kept aside for a final test.** The settings were chosen and measured on the same documents, so the scores are slightly flattering.

## 3. Bigger evaluations, with more repetitions

The scan, verdict and picture evaluations ran each setup once, and so did the model chosen for rewriting rules. A model can answer differently each time, so one run shows only large differences. I would run every setup at least five times and report the average and the spread. I would also evaluate the whole flow from upload to report, because so far each step was measured on its own.

## 4. More models

| Step | Compared | Chosen |
|---|---|---|
| Rewriting rules | Sonnet 5.6, Haiku 5.5, GPT-6 Luna, GLM 5.3 Flash | Sonnet 5.6 |
| Scanning chunks | GPT-6 Luna, Haiku 5.5, GLM 5.3 Flash | GPT-6 Luna |
| Final verdict | Gemini Helium, Sonnet 5.6, GLM 5.3 Flash | Gemini Helium |
| Reading pictures | Gemini 3.8 Flash, Haiku 5.5, Muse Spark 1.3 | Gemini 3.8 Flash |

I would add Opus 5.6 for verdicts and pictures, where it was never tested, and try more than one effort level for the verdict.

## 5. Several prompts

The scan, verdict and picture evaluations compared models using one prompt each. A different prompt could change the results, or even which model wins. I would write a few versions for each step and compare them on the same data, for example with and without worked examples.

## 6. Different thresholds

| Setting | Now | What was compared when choosing it |
|---|---|---|
| Shown as a problem | confidence from 75 | Nothing else |
| Shown as a potential problem | confidence from 40 | Only 10 and 40 |
| Chunk size | 12,000 tokens | Only 6,000 and 12,000 |
| Overlap between chunks | 300 tokens | Nothing else |

The two confidence thresholds are cheap to tune, because they are applied to saved answers without new LLM calls. They should be chosen on harder documents, and again for each model, since models express confidence differently.
