"""Central configuration: paths, model names, retrieval settings and thresholds.

Every module reads its settings from here. Values that change per machine come
from the environment (``.env``, see ``.env.example``) with a default.
"""

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

# config.py lives in src/industrial_maintenance_assistant/, two levels below the root.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# An explicit path makes the .env load work whatever the current directory is.
load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = PROJECT_ROOT / "data"
MANUAL_PDF = DATA_DIR / "raw" / "TM-9-6115-642-10.pdf"

PROCESSED_DIR = DATA_DIR / "processed"
FAULTS_CSV = PROCESSED_DIR / "faults.csv"
ASSETS_CSV = PROCESSED_DIR / "assets.csv"
INVENTORY_CSV = PROCESSED_DIR / "inventory.csv"
INCIDENTS_CSV = PROCESSED_DIR / "incidents.csv"
INCIDENTS_DB = PROCESSED_DIR / "incidents.db"
# Hand-written technician wording of each corrective incident (merged by the generator).
SYMPTOM_TEXTS_CSV = PROCESSED_DIR / "symptom_texts.csv"
CHUNKS_JSONL = PROCESSED_DIR / "chunks.jsonl"

INDEX_DIR = DATA_DIR / "index"
EVAL_DATA_DIR = DATA_DIR / "eval"
RUNTIME_DIR = DATA_DIR / "runtime"

# Owned by Person 3 (agent); defined here so that nobody else edits this file later.
CHECKPOINT_DB = RUNTIME_DIR / "checkpoints.db"
WORK_ORDERS_DIR = PROJECT_ROOT / "work_orders"
# Work orders created by the agent: one row each (the incident log stays read-only).
WORK_ORDERS_DB = RUNTIME_DIR / "work_orders.db"

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
# nomic-embed-text expects a task prefix: documents and queries are embedded differently.
EMBED_DOCUMENT_PREFIX = "search_document: "
EMBED_QUERY_PREFIX = "search_query: "

# "Today" for the incident history, fixed so that counts and windows are reproducible.
AS_OF_DATE = date.fromisoformat(os.getenv("AS_OF_DATE", "2026-11-30"))

SEARCH_TOP_K = 5
# Candidates taken from each retriever (BM25 and vector) before the RRF fusion.
SEARCH_CANDIDATES = 20
# Standard constant of Reciprocal Rank Fusion: score = sum(1 / (RRF_K + rank)).
RRF_K = 60
CHROMA_COLLECTION = "tm_9_6115_642_10"

# Calibrated in Phase 4 on 43 in-manual and 10 out-of-manual technician sentences: any value
# from 0.54 to 0.59 keeps all 36 correct matches and rejects 9 of 10 out-of-manual ones;
# 0.55 sits at the low end to favour recall (the demo sentence scores 0.604).
SYMPTOM_MATCH_THRESHOLD = 0.55
# match_symptom returns this many candidates; the right one was in the top 3 for 43/43.
SYMPTOM_CANDIDATES = 3
# Two corrective incidents of the same symptom this close count as a repeat failure.
REPEAT_FAILURE_DAYS = 90

# Agent limits (Person 3).
MAX_TOOL_CALLS = 6
MAX_REVISIONS = 2
RECURSION_LIMIT = 50
MAX_HYPOTHESES = 3
# Longest tool result (characters) given back to the LLM; longer lists are trimmed by item.
TOOL_RESULT_MAX_CHARS = 6000
MAX_WARNINGS_PER_STEP = 2
# Work-order priority: "high" when the machine has an open incident or fails this often.
PRIORITY_MTBF_DAYS = 30

# Ollama generation settings
# Room for the system prompt and up to MAX_TOOL_CALLS tool results.
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "16384"))
OLLAMA_TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE", "0.1"))
# Most tokens one LLM call may write. The longest real output is about 520 tokens (the
# diagnosis summary); qwen3.8:27b sometimes keeps writing whitespace inside a JSON answer
# until the context is full (minutes), and this cap ends such a call in about 15 s.
LLM_MAX_TOKENS = 1024
# The model's built-in "thinking" stays off: the quality we measure must come from our
# prompts, tools and code checks, not from the model provider's own reasoning.
LLM_REASONING = False

# LangSmith observability
LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY")
LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", "industrial-maintenance-assistant")
LANGSMITH_TRACING = os.getenv("LANGSMITH_TRACING", "true" if LANGSMITH_API_KEY else "false")
# Accounts created in the EU region must send their traces to the EU endpoint.
LANGSMITH_ENDPOINT = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")

# Turn LangSmith tracing on when an API key is provided.
if LANGSMITH_API_KEY:
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_PROJECT"] = LANGSMITH_PROJECT
    os.environ["LANGSMITH_API_KEY"] = LANGSMITH_API_KEY
    os.environ["LANGSMITH_ENDPOINT"] = LANGSMITH_ENDPOINT

# Metadata attached to the LangSmith traces of the agent.
LANGSMITH_METADATA = {
    "project": "industrial-maintenance-assistant",
    "role": "P3-agent",
}
