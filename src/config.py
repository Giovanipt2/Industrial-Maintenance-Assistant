"""Shim module re-exporting the package config for backwards compatibility.

Modules in src/data_tools/, src/knowledge/ and scripts/ import ``config``
directly.  The canonical config now lives in
``src/industrial_maintenance_assistant/config.py``; this shim re-exports
everything so existing imports keep working.
"""

from __future__ import annotations

from industrial_maintenance_assistant.config import (  # noqa: F401
    PROJECT_ROOT,
    DATA_DIR,
    MANUAL_PDF,
    PROCESSED_DIR,
    FAULTS_CSV,
    ASSETS_CSV,
    INVENTORY_CSV,
    INCIDENTS_CSV,
    INCIDENTS_DB,
    SYMPTOM_TEXTS_CSV,
    CHUNKS_JSONL,
    INDEX_DIR,
    EVAL_DATA_DIR,
    RUNTIME_DIR,
    CHECKPOINT_DB,
    WORK_ORDERS_DIR,
    OLLAMA_BASE_URL,
    LLM_MODEL,
    EMBED_MODEL,
    EMBED_DOCUMENT_PREFIX,
    EMBED_QUERY_PREFIX,
    AS_OF_DATE,
    SEARCH_TOP_K,
    SEARCH_CANDIDATES,
    RRF_K,
    CHROMA_COLLECTION,
    SYMPTOM_MATCH_THRESHOLD,
    SYMPTOM_CANDIDATES,
    REPEAT_FAILURE_DAYS,
    MAX_TOOL_CALLS,
    MAX_REVISIONS,
    RECURSION_LIMIT,
    OLLAMA_NUM_CTX,
    OLLAMA_TEMPERATURE,
    LANGSMITH_API_KEY,
    LANGSMITH_PROJECT,
    LANGSMITH_TRACING,
)