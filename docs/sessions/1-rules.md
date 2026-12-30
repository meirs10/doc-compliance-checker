# Session 1: rules handling

**Goal:** turn rules typed as notes or requests into clearly written rules, and let the user accept, change or decline each suggestion.

**You own:** `backend/app/rules`, `backend/tests/rules`, `backend/evals/rules`, `frontend/src/features/rules`

**Interface to keep:** `async refine_rules(rules: list[str], llm: LLMClient) -> list[RuleGuide]`, one per rule and in the same order

## How it works

1. The user types one or more rules, one per line. They are saved first, so a failed LLM call loses nothing.
2. One call sends every rule that has no suggestion yet to `RULES_MODEL`. It sees only the rules, never a document.
3. An answer without exactly one rewrite per rule is rejected, because a suggestion could end up on the wrong rule.
4. The user accepts the suggestion, changes it, or keeps their own wording. The result is stored in `RuleGuide.interpretation`. Only approved, enabled rules are used in a check.
5. If the call fails, the user can ask again or approve their own wording without a suggestion.

The other lists in `RuleGuide` (`counts`, `does_not_count`, `tricky_examples`) stay empty. The first plan filled them; see `docs/decisions.md` for why that changed.

## Changing the prompt or the model

Run the evaluation again and compare. See "Evaluation" in `README.md`.
