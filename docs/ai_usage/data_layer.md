# AI usage — Data layer (roles 1 and 2)

Log of the AI assistance used to build the knowledge base and the data tools.
One entry per phase of the work plan (`docs/ai_usage/prompt_data_layer.md`).
Person 4 consolidates these entries into `AI_USAGE.md`.

## 2026-11-26 — Phase 0: Repository setup
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a reproducible `uv` environment, central configuration and the folder skeleton of the data layer.
- AI produced: `pyproject.toml` (description, runtime/dev/eval dependencies, ruff and pytest settings), `uv.lock`, `.gitignore` additions, `.env.example`, `config.py` (paths, models, `AS_OF_DATE`, retrieval settings, thresholds), `knowledge/` and `data_tools/` packages, `tests/conftest.py` (skips `ollama` tests when the server is down), this log; moved `docs/AI_Usage.md` to `AI_USAGE.md`. A first attempt that included the MCP libraries was reverted after the group dropped MCP.
- Checked or changed by the user: TODO (user)
