"""Smoke test of the Streamlit app with a scripted LLM: the demo diagnosis from end to end."""

from pathlib import Path

from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest

from industrial_maintenance_assistant.agent.nodes import PlanDecision

APP = Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py"
TIMEOUT_S = 30


def click(app: AppTest, label: str) -> AppTest:
    """Click the button with this label and run the app again."""
    button = next(button for button in app.button if button.label == label)
    return button.click().run()


def texts(app: AppTest) -> str:
    """All the Markdown of the page, as one string."""
    return "\n".join(element.value for element in app.markdown)


def test_demo_diagnosis_reject_then_approve_in_the_app(
    script_llm: object, candidates: list[dict], runtime: Path, diagnosis_replies: list[object]
) -> None:
    script_llm(
        *diagnosis_replies,
        PlanDecision(order=[2, 5], plan_notes="Coolant first, as asked."),
        AIMessage("WO-0130 written for GEN-03: loose fan belt."),
    )
    app = AppTest.from_file(str(APP), default_timeout=TIMEOUT_S).run()
    app = click(app, "Diagnosis: GEN-03 overheating")
    assert [header.value for header in app.subheader] == ["Supervisor approval"]
    assert "**intake** · Intent: diagnosis on GEN-03." in texts(app)

    app = click(click(app, "Fill the demo comment"), "Reject with comment")
    assert "**Revised plan**" in texts(app)
    assert app.text_input(key="comment").value == ""
    assert "Planner: Coolant first, as asked." in [element.value for element in app.caption]

    app = click(app, "Approve")
    assert [header.value for header in app.subheader] == ["Result"]
    assert app.metric[0].value == "completed"
    assert "WO-0130 written for GEN-03: loose fan belt." in texts(app)
    assert (runtime / "work_orders" / "WO-0130.md").is_file()
    assert not app.exception
