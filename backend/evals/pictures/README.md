# Picture reading eval

Each vision model reads all 43 pictures of the dataset once, with the app's own prompt and picture preparation. Run on 30 December 2026.

    uv run python -m evals.pictures.run
    uv run python -m evals.pictures.score

| | OCR | Haiku 5.5 | Gemini 3.8 Flash | Muse Spark 1.3 |
|---|---|---|---|---|
| Labelled texts copied | 30 of 30 | 30 of 30 | 30 of 30 | 30 of 30 |
| Pictures without an answer in the first run | 0 | 7 | 0 | 0 |
| Median seconds per picture | | 17 | 22 | 30 |
| Cost of 43 pictures | | $0.04 | $0.27 | $0.70 |

- **Haiku's seven failures** were lost connections, and the cause is not known. They were asked again on their own and all answered. `results.json` has those second answers, and `results-first-run.json` has the run as it happened. Haiku's time in the table includes them.
- **The labelled texts do not separate the models.** They are clear enough that OCR alone copies all of them. Differences come from comparing disputed words and numbers with the pictures by eye.
- **One run per picture** cannot separate small differences.
- **Changed since this run:** pictures over 1,500 pixels are now also sent in tiles, which affects six pictures of `systems-engineering-plan`. Read again by Gemini in the app, the two screenshots gave more text and the other four almost the same.

## What the disputed pictures show

- **Gemini** copied the most and made the fewest mistakes on readable text. It was the only one to get `MIL-STD-188-114A` and `METHOD 510.6` right in the blurry table (`systems-engineering-plan`, `img3`). But it never marked anything as unreadable, and in that same table it made up a row of numbers that are too small to read.
- **Haiku** misread those two as `184A` and `510.5`, and left out the clock and date in one screenshot (`img6`). It said what it was unsure of in 13 pictures.
- **Muse** changed readable text: `2 megabits` became `1 megabyte` (`img3`), three zeros in a pie chart became `8`, `3` and `3` (`img9`), and `scarce/ valuable` became `biodiversity` (`trainee-welfare`, `img7`).
