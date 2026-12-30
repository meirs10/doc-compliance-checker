# Design decisions

| Decision | Why | Alternative considered |
|---|---|---|
| Read the whole document, no RAG | Retrieval returns the best matches and can silently skip a violation. "No violations found" is only meaningful if everything was read. | RAG pipeline. Set aside for now; it could later fetch related passages for the final verdict. |
| Size decides the path | A strong model reading a short text in one go is simple and accurate. Accuracy drops as inputs grow, so large documents are read in small chunks. | One path for every size. |
| Direct path limit of 10,000 tokens | Asked for every violation in a long text, a model may list some and stop. A low limit keeps the direct path to short documents. This is a starting guess. | 40,000 tokens; or going section by section on the direct path too. |
| Small LLM flags, smart LLM decides | The first pass aims to miss nothing (recall). The second removes false alarms (precision). | The smart LLM for everything. |
| One rule per call | Results are easy to trace, retry and explain. | All rules in one prompt. |
| The user approves a guide for each rule | Rules are often vague. A guide with tricky examples makes the meaning explicit and helps the small LLM spot violations that contain no number. | Sending the raw rule text. |
| Two rule scopes, passage and document | "Must include a revision history" cannot be judged from one passage and has no quote to show. | Treating every rule as a passage rule. |
| Code validates quotes | A model can invent or alter a quote. Checking the text is exact and free. | Asking a model to check. |
| `needs_review` as a fourth outcome | An uncertain finding should be visible, not counted as a violation or hidden. | Only violated, passed and not checked. |
| No special handling when a document produces very many candidates | It may never happen. `Judgment.candidate_count` records the number so the evaluation can show it. | Sending the whole section once most of it is flagged. |
| OpenRouter as the provider | One key gives access to several model vendors, so a model can be swapped in `.env`, for example if one refuses military text. | Calling one vendor directly. |
| One `contracts.py` for all components | Components can be built separately and still fit together. Frontend types are generated from it. | Separate types per component. |
| SQLite with JSON records | No server to install, and the records are the same objects the code uses. | PostgreSQL; plain files. |
| Two independent readers for each picture, compared in code | The judge sees only text, so a misread number would go unnoticed. Two different kinds of reader rarely make the same mistake, and comparing them is exact and free. | One vision model; or a model that merges both results, which would hide the disagreement. |
| RapidOCR as the first reader | Installs with pip, includes its models and runs offline. Its defaults are changed: it would shrink large pictures and drop uncertain lines. | Tesseract needs a separate install. Cloud OCR sends documents to one more company. |
| The vision model gets each rule and its meaning, not the examples | The examples contain values such as "50 km", which it might then see in a blurry picture. The rules may only add detail to the description. | The full guide; or no rules at all. |
| Large pictures go to the vision model as an overview plus full-size tiles | Gemini gives a picture of any size about the same number of tokens. Joined into one picture of 2,430 pixels, three dataset pictures lost a readable phrase and had misspellings corrected; 1,500 pixel tiles kept them. | Sending the picture as it is. |
| Only the vision model is retried | OCR gives the same result for the same picture. A model's refusal, cut-off or malformed answer may not repeat. | Retrying both. |
| A picture nobody could read stops every rule from passing | It could contain a violation, and a failed check is never a pass. If one reader worked, the picture is "partly checked" and does not block. | Only a warning. |
| A quote found only in a picture's description needs review | The description is the model's wording, not text from the document. | Treating all matches the same. |
| Text deleted with tracked changes gives a warning and is not judged | It can still be read by anyone who opens the file, but it is not part of the current text. | Judging it; ignoring it. |
| The first table row is taken as the header | A bare "50" is useless without "Range (km)", while a wrong guess only repeats some text. The exception is a two-column table that starts with a value, such as "Range, 50 km". | Trusting Word's header setting, which is rarely set. |
| Polling once a second for progress | Simple to build and explain. | Server-sent events. |
| Evaluation uses real public documents with planted problems | Real documents bring the messy layouts and near-misses that invented ones lack, and planting the problems means the right answers are known. Violations already in the originals are labelled too. | Fully invented documents; or real documents labelled by hand with nothing planted, which gives few violations per rule. |
| Evaluation labels also mark look-alikes and debatable places | Look-alikes measure false alarms. Debatable places are left out of the score, so it does not depend on one person's opinion. | Labelling violations only. |
| EMF and WMF pictures are drawn by Windows, at 200 dpi | Pillow already does it, so it needs no new dependency. Elsewhere they are reported as not checked. | Adding LibreOffice, a large install for a rare format; leaving them unread. |
| Gemini 3.8 Flash reads the pictures | On the 43 dataset pictures it made the fewest mistakes on readable text, for $0.27. It never says that something is unreadable and can make up numbers that are too small to read, so the comparison with OCR stays important. | Haiku 5.5, cheaper but with more misreadings; Muse Spark 1.3, which changed readable text; Opus 5.6, not tested. |
| OCR uses 4 processor threads for each picture | With all 24 cores it was three times slower, gave the same text, and delayed the rest of the app. | The library's default. |
