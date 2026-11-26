"""Configuration for the Industrial Maintenance Assistant (Person 3)."""

from __future__ import annotations

import os
from pathlib import Path
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = _PROJECT_ROOT / "data" / "processed"
WORK_ORDERS_DIR = _PROJECT_ROOT / "work_orders"
CHECKPOINT_DB = _PROJECT_ROOT / "data" / "checkpoints.sqlite"

# ---------------------------------------------------------------------------
# LLM / model
# ---------------------------------------------------------------------------
class Settings(BaseModel):
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model_name: str = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
    temperature: float = float(os.getenv("OLLAMA_TEMPERATURE", "0.1"))
    langsmith_api_key: str | None = os.getenv("LANGSMITH_API_KEY")
    langsmith_project: str = os.getenv("LANGSMITH_PROJECT", "industrial-maintenance-assistant")
    langsmith_tracing: bool = os.getenv("LANGSMITH_TRACING", "false").lower() == "true"

    # MCP server configuration (Roles 1+2 serve tools over MCP)
    mcp_servers: dict[str, dict] = {
        "maintenance-data": {
            "command": "python",
            "args": ["-m", "src.data_tools.mcp_server"],
            "transport": "stdio",
        },
        "knowledge": {
            "command": "python",
            "args": ["-m", "src.knowledge.mcp_server"],
            "transport": "stdio",
        },
    }

    # Limits
    max_tool_calls: int = 6
    max_revisions: int = 2
    similarity_threshold: float = 0.5


settings = Settings()

# ---------------------------------------------------------------------------
# LangSmith setup
# ---------------------------------------------------------------------------
if settings.langsmith_tracing and settings.langsmith_api_key:
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_TRACING"] = "true"