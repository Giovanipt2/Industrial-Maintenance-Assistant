"""Industrial Maintenance Assistant — agentic maintenance diagnostic agent."""

from .agent.api import start_run, resume_run, get_result

__all__ = ["start_run", "resume_run", "get_result"]

__version__ = "0.1.0"


def main() -> None:
    print("Hello from industrial-maintenance-assistant!")
