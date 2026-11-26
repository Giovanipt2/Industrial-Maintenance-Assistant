# AI Usage — Industrial Maintenance Assistant

## LLM and stack choices

| Layer | Choice | Notes |
|---|---|---|
| LLM | Ollama · `qwen3.8:27b` (demo on M5 Pro), `qwen2.5:7b` (other laptops), **Nemotron 3.5 Super** (alternative large model) | Model name set in `.env`; change from default requires announcement in group chat |
| Embeddings | `nomic-embed-text` | — |
| Retrieval | ChromaDB (persistent) + BM25 | — |
| Structured data | SQLite + pandas | — |
| Orchestration | LangGraph + SQLite checkpointer | — |
| Observability | LangSmith (key in `.env`, never committed) | Local JSONL logs as fallback |
| Evaluation | Custom metrics + RAGAS | — |
| UI | Streamlit | — |

## Nemotron 3.5 Super

Nemotron 3.5 Super is available as an alternative LLM option alongside Qwen models. To use it:

1. Add `nemotron-3.5-super` (or the appropriate Ollama model name) to `.env` under the LLM model setting.
2. Ensure the model is pulled in Ollama: `ollama pull nemotron-3.5-super` (or equivalent).
3. Update `.env.example` if the default changes.

Do not commit `.env` with real API keys.

## Rules

- If a contract changes, the owner announces it in the group chat before pushing.
- Each person writes their AI-usage notes in `docs/ai_usage/personN.md`; Person 4 merges them into `AI_USAGE.md` at the end of each session.
- `.env` is never committed (see `.env.example`).
