# Session 1: rules handling

**Goal:** turn a rule typed by the user into a guide that both LLMs can apply consistently, and let the user correct and approve it.

**You own:** `backend/app/rules`, `backend/tests/rules`, `frontend/src/features/rules`

**Interface to keep:** `async refine_rule(text: str, llm: LLMClient) -> RuleGuide`

## Already working

The API can create, refine, approve, enable and delete rules. The UI has a basic editor. Refining an approved rule removes its approval, and only approved, enabled rules are used in a check.

## Build

1. **Refinement prompt.** Call `llm.complete_json("smart", ...)` with `RuleGuide` as the schema. The guide should:
   - state the interpretation in one or two sentences, including any assumption made about a vague rule
   - choose the scope: `passage` if one passage can break the rule, `document` if the whole document is needed, such as "must include a revision history"
   - list what counts and what does not, with near misses such as dates, section numbers and part numbers
   - give tricky examples of both kinds, including violations without digits ("fifty kilometres", "twice the previous range", "can spot a truck from across the valley")
2. **Editing.** Let the user add, edit and remove tricky examples as well. Everything the user changed must be what gets approved.
3. **Failures.** An `LLMError` already reaches the UI as a message and the rule stays saved. Make sure the user can retry.

The approved guide is the text both judging prompts will contain, so keep it short and specific.

## Done when

- These rules produce sensible guides with a real key: "No numeric performance figures", "Must include a revision history", "Do not name suppliers", and one deliberately vague rule.
- An edited guide is stored exactly as the user approved it.
- The checks in `CLAUDE.md` pass.
