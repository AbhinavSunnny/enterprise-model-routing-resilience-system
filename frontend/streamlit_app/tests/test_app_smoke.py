"""Smoke tests for the standalone Model Routing & Resilience dashboard."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
CORE_SECTIONS = ["Routing Resilience", "Overview", "Metrics", "AI Assistant"]


@pytest.fixture(autouse=True)
def _fast_unreachable_services(monkeypatch):
    monkeypatch.setenv("MRE_API_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("MRE_PROMETHEUS_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


def test_app_runs_with_router_as_default_and_clean_branding():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()

    assert not at.exception, at.exception
    assert at.title[0].value == "Model Routing & Resilience"
    assert at.sidebar.radio[0].value == "Routing Resilience"
    visible_text = "\n".join(item.value for item in at.markdown if hasattr(item, "value"))
    assert "Legacy" not in visible_text
    assert "Project" not in visible_text


def test_core_sections_render_without_exception():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()

    for section in CORE_SECTIONS:
        at.sidebar.radio[0].set_value(section).run()
        assert not at.exception, f"Exception in section: {section}"
