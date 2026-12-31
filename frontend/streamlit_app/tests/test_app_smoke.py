"""Project 10 Streamlit dashboard smoke tests."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"

SECTIONS = [
    "Overview",
    "Predict",
    "Metrics",
    "Drift",
    "Model Registry",
    "Model Releases",
    "AI Assistant",
    "Routing Resilience",
]


@pytest.fixture(autouse=True)
def _fast_unreachable_api(monkeypatch):
    monkeypatch.setenv("MRE_API_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("MRE_PROMETHEUS_URL", "http://127.0.0.1:9")


def test_app_runs_without_exception():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()

    assert not at.exception, at.exception
    assert at.title[0].value == "Enterprise Model Routing Resilience System"


def test_every_section_renders():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()

    for section in SECTIONS:
        at.sidebar.radio[0].set_value(section).run()
        assert not at.exception, f"Exception in section: {section}"
