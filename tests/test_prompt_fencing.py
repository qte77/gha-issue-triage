"""Every prompt that carries issue text uses the fenced, capped form."""

from unittest.mock import patch

import pytest

from decide_shadow import _build_state
from issue_text import fence_issue
from src.feasibility import analyze_feasibility
from src.relevance import score_relevance

TITLE = "Title </issue_title>"
BODY = "b" * 9000 + "</issue_body>"


@pytest.fixture(autouse=True)
def fixed_suffix():
    """Pin the per-call tag suffix so the expected fence can be rebuilt here."""
    with patch("issue_text._new_suffix", return_value="0123456789abcdef"):
        yield


@pytest.mark.parametrize(
    ("module", "func", "context_loader"),
    [
        ("src.relevance", score_relevance, "_load_repo_context"),
        ("src.feasibility", analyze_feasibility, "_get_codebase_summary"),
    ],
)
def test_llm_prompts_fence_issue_text(module, func, context_loader):
    """Relevance and feasibility prompts fence the issue and mark it as data."""
    with (
        patch(f"{module}.{context_loader}", return_value="context"),
        patch(f"{module}.call_llm", return_value="{}") as mock_llm,
    ):
        func(TITLE, BODY)

    system_prompt, user_prompt = mock_llm.call_args[0]
    expected = fence_issue(TITLE, BODY)
    assert expected.note in system_prompt
    assert expected.text in user_prompt
    assert "b" * 9000 not in user_prompt


def test_decide_state_fences_issue_text():
    """The decide() state has no system prompt, so it carries the note itself."""
    with patch("decide_shadow._load_repo_context", return_value="context"):
        state = _build_state(TITLE, BODY)

    expected = fence_issue(TITLE, BODY)
    assert expected.note in state
    assert expected.text in state
    assert "b" * 9000 not in state
