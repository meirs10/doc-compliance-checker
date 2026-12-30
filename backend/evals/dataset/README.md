# Evaluation dataset

Seven real, public military documents with problems planted in them, five rules for each, and a label for every place where a rule is broken.

**These are modified test copies, not official documents.** Every page footer says so. Names, phone numbers, places, equipment data and pictures were added or changed and are fictional.

| Document | What it is | Size | Tokens | Pictures | Violations (planted) | In pictures | Look-alikes | Debatable |
|---|---|---|---|---|---|---|---|---|
| `sonar-support` | Contract for supporting a helicopter sonar | 132 KB | 1,418 | 2 | 9 (7) | 1 | 11 | 0 |
| `threat-simulator-maintenance` | Contract for repairing radar threat simulators | 128 KB | 8,872 | 2 | 20 (10) | 3 | 12 | 3 |
| `weapon-release-certificate` | Certificate that clears a weapon for use on aircraft | 202 KB | 10,678 | 4 | 14 (10) | 3 | 10 | 0 |
| `design-organisation-exposition` | Handbook of an aircraft design company | 243 KB | 18,824 | 3 | 38 (12) | 5 | 6 | 1 |
| `satcom-operations` | Draft contract for running satellite communications | 182 KB | 25,232 | 4 | 45 (10) | 5 | 8 | 9 |
| `systems-engineering-plan` | Engineering plan of a development program | 2.4 MB | 42,601 | 20 | 24 (8) | 2 | 7 | 0 |
| `trainee-welfare` | Policy on the welfare of recruits | 1.8 MB | 43,329 | 8 | 13 (9) | 5 | 15 | 1 |
| **Total** | | | | | **163 (66)** | **24** | **69** | **14** |

Tokens are the app's estimate before pictures are read; the text found in pictures adds to them. The first three documents stay under the app's limit of 15,000, so they take the direct path. The other four are read in chunks.

## Label files

`<name>.labels.json` holds the rules and labels for `<name>.docx`.

- `rules`: the text as a user would type it, a finished guide (the same fields as `RuleGuide`, without tricky examples), and the `expected` outcome.
- `labels`: one entry per place, with the exact `quote`, the reader's `block` ID, whether it is `planted` or was in the `original`, and `why`.

| Verdict | Meaning |
|---|---|
| `violation` | Breaks the rule. With `missing`, the document lacks something it must contain, so there is no quote. |
| `allowed` | Looks like a violation but is fine. Reporting it is a false alarm. |
| `debatable` | Reasonable people could disagree. Do not count it either way. |
| `satisfied` | The passage that fulfils a "must contain" rule. |

## Two ways to use the rules

- **Whole flow:** send only `text` and let the app draft its own guide. If that guide reads a rule differently from the one here, some mismatches come from the guide, not from the checking.
- **Checking only:** use the `guide` from the label file. It was written by hand for this dataset, and the labels follow it.

## Scoring

- Match a finding to a label by rule and block, not by exact quote. One block can hold several labels, and a chart has one label for all its values.
- A violation with no finding is a miss.
- A finding on an `allowed` label is a false alarm. A finding with no label is probably one too, but look at it first: a label could be missing.
- `picture` marks text that is only inside a picture. Report these separately, since they also test the OCR and vision steps.

## Limits

- `systems-engineering-plan` contains five EMF pictures, which the app can only read on Windows. Elsewhere none of its rules can end as "passed" in the app, whatever `expected` says.
- `systems-engineering-plan` and the short lines of `trainee-welfare` were checked with wide word searches for each rule, not read line by line. An original violation in unusual words could be unlabelled there.
- One person's judgement decided the labels, with a reason given for each.
- The rules were written for this dataset. They are not the publishers' own rules.

## Sources and rights

| Document | Original | Country |
|---|---|---|
| `sonar-support` | [AQS-18A dipping sonar support, statement of work (N00421-15-R-0084)](https://sam.gov/opp/495eca09d7144415410a49bac59a03aa/view) | US |
| `threat-simulator-maintenance` | [AMES, CEESIM and RFGEN simulator maintenance, statement of work (N6893620R0089)](https://sam.gov/opp/124a8d02e20c431282c5fbc360a5aedf/view) | US |
| `weapon-release-certificate` | [RA 1350 model Air Launched Weapon Release Certificate, UK Military Aviation Authority](https://www.gov.uk/government/publications/regulatory-article-ra-1350-the-air-launched-weapon-release-certificate) | UK |
| `design-organisation-exposition` | [Design Organisation Exposition template, UK Military Aviation Authority (DAOS)](https://www.gov.uk/government/publications/design-approved-organization-scheme-daos) | UK |
| `satcom-operations` | [MILSATCOM Satellite Operations and International Partners Support, draft performance work statement (SATOPSII2025)](https://sam.gov/opp/a511f69ca1854797945a3027f8416e34/view) | US |
| `systems-engineering-plan` | [Systems Engineering Plan Outline 4.1, US Department of Defense. Distribution Statement A, approved for public release (DOPSR 23-S-1904)](https://www.cto.mil/wp-content/uploads/2023/06/SEP-Outline-4.1.docx) | US |
| `trainee-welfare` | [JSP 822 Volume 4, Care and welfare in training, UK Ministry of Defence](https://www.gov.uk/government/publications/jsp-822-governance-and-management-of-defence-individual-training-education-and-skills) | UK |

- **UK documents:** Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). The licence does not cover crests and logos, so these were replaced with neutral ones.
- **US documents:** Published by the US Government on SAM.gov and cto.mil. Works of the US Government have no copyright in the United States (17 U.S.C. 105). `systems-engineering-plan` is also marked as approved for public release (Distribution Statement A).

Neither government endorses this project. Beyond the planted problems, real people's names, direct email addresses, file metadata and logos were removed or replaced. Each label file has the SHA-256 of the original, so the source version can be identified.
