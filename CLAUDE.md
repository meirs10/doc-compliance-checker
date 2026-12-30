# Working in this repo

Read `README.md` first: it has the approved architecture, the rules that must always hold, and who owns which folder. If your task is one of the three components, also read its brief in `docs/sessions/`.

## Working agreement

- The architecture is approved. If something in it looks wrong, explain why and ask before changing it.
- Stay inside your component's folders. `contracts.py`, `llm.py`, `runner.py`, `main.py` and `.env.example` are shared: ask the user before changing them, and keep such a change in its own commit.
- Keep code small and plain. The author has to explain every part of it aloud, so avoid extra layers, options and dependencies.
- Record a new design decision, with its reason, in `docs/decisions.md`.
- Never print, log or commit the contents of `.env`.
- AI conversations are part of the submission. If another AI tool is used, such as Gemini, export that conversation to `ai-transcripts/` too.

## Before saying a task is done

- `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` pass in `backend`.
- `npm run build` passes in `frontend`.
- The change was tried in the running app. Say plainly if it was not tried with a real LLM key.
- `IS_PLACEHOLDER` is `False` and the status table in `README.md` is updated once a component is real.

## Tests

Unit tests use no network: give the component a fake `LLMClient` with the same `complete_json` method. Test decisions the code makes, not the wording of prompts.
