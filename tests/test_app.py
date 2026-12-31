"""Tests for app.py — event dispatch orchestrator."""

import json
from unittest.mock import patch

import pytest

from config import AppSettings
from errors import TriageFailure, TriageFailureError
from src.app import main


def _write_event(
    tmp_path,
    event_name,
    action,
    issue_number=1,
    title="Test",
    body="body",
    association="OWNER",
    **settings,
):
    """Helper: write a GitHub event payload and return settings pointing at it."""
    payload = {
        "action": action,
        "issue": {
            "number": issue_number,
            "title": title,
            "body": body,
            "author_association": association,
        },
    }
    event_file = tmp_path / "event.json"
    event_file.write_text(json.dumps(payload))
    return AppSettings(github_event_name=event_name, github_event_path=str(event_file), **settings)


@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "low",
        "reasoning": "",
        "estimated_effort": "hours",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 8, "category": "bug", "irrelevant": False, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_dispatches_opened_issue(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, tmp_path
):
    """Opened issue triggers full pipeline, applies labels, posts summary."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "opened")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_dup.assert_called_once()
    mock_rel.assert_called_once()
    mock_feas.assert_called_once()
    mock_labels.assert_called_once_with(1, ["good first issue", "bug"])
    mock_post.assert_called_once()


@patch("src.app.apply_labels")
@patch("src.app.analyze_feasibility")
@patch("src.app.score_relevance")
@patch("src.app.find_duplicates")
def test_main_skips_non_issue_event(mock_dup, mock_rel, mock_feas, mock_labels, tmp_path):
    """Non-issue events are skipped without calling any triage functions."""
    # Arrange
    settings = _write_event(tmp_path, "push", "")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_dup.assert_not_called()
    mock_rel.assert_not_called()


@patch("src.app.apply_labels")
@patch("src.app.analyze_feasibility")
@patch("src.app.score_relevance")
@patch("src.app.find_duplicates")
def test_main_skips_closed_action(mock_dup, mock_rel, mock_feas, mock_labels, tmp_path):
    """Closed action is skipped."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "closed")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_dup.assert_not_called()


@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "low",
        "reasoning": "",
        "estimated_effort": "hours",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 8, "category": "bug", "irrelevant": False, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_dispatches_labeled_issue(mock_dup, mock_rel, mock_feas, mock_labels, tmp_path):
    """Labeled action triggers the pipeline (used by label-gated self-triage)."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "labeled")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_dup.assert_called_once()
    mock_labels.assert_called_once()


@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "high",
        "reasoning": "",
        "estimated_effort": "weeks",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 2, "category": "invalid", "irrelevant": True, "reasoning": ""},
)
@patch(
    "src.app.find_duplicates",
    return_value=[{"number": 5, "title": "Dup", "score": 0.85}],
)
def test_main_duplicate_and_irrelevant_labels(mock_dup, mock_rel, mock_feas, mock_labels, tmp_path):
    """Duplicate + irrelevant issue gets both labels."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "opened")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_labels.assert_called_once()
    labels = mock_labels.call_args[0][1]
    assert "duplicate" in labels
    assert "invalid" in labels


@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "no",
        "complexity": "high",
        "reasoning": "",
        "estimated_effort": "",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 2, "category": "feature", "irrelevant": True, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_irrelevant_suppresses_category_label(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, tmp_path
):
    """When relevance.irrelevant=true, category label (e.g. 'feature') is suppressed."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "opened")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_labels.assert_called_once()
    labels = mock_labels.call_args[0][1]
    assert "invalid" in labels
    assert "feature" not in labels


@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "medium",
        "reasoning": "",
        "estimated_effort": "days",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 8, "category": "feature", "irrelevant": False, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_relevant_applies_category_label(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, tmp_path
):
    """When relevance.irrelevant=false, the category label is applied as before."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "opened")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_labels.assert_called_once()
    labels = mock_labels.call_args[0][1]
    assert "feature" in labels
    assert "invalid" not in labels


# ---------------------------------------------------------------------------
# C8: main() catches TriageFailureError, calls post_failure, exits non-zero
# ---------------------------------------------------------------------------


@patch("src.app.post_failure")
@patch(
    "src.app.find_duplicates",
    side_effect=TriageFailureError(
        TriageFailure(
            class_name="llm-rate-limit",
            status=429,
            summary="LLM backend rate-limit hit (HTTP 429).",
            fix_markdown="Re-run after Retry-After.",
        )
    ),
)
def test_main_catches_triage_failure_and_exits(mock_find_duplicates, mock_post_failure, tmp_path):
    """main() catches TriageFailureError, calls post_failure, exits with code 1."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "opened", issue_number=42)

    # Act
    with patch("config.settings", settings), pytest.raises(SystemExit) as exc_info:
        main()

    # Assert: sys.exit(1) was called
    assert exc_info.value.code == 1
    # Assert: post_failure was called with correct issue number and failure payload
    mock_post_failure.assert_called_once()
    call_args = mock_post_failure.call_args
    assert call_args[0][0] == 42  # issue_number
    assert call_args[0][1].class_name == "llm-rate-limit"


# ---------------------------------------------------------------------------
# decide() shadow mode wiring — off by default, opt-in via config.settings
# ---------------------------------------------------------------------------


@patch("src.app.run_shadow")
@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "low",
        "reasoning": "",
        "estimated_effort": "hours",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 8, "category": "bug", "irrelevant": False, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_decide_shadow_off_never_calls_run_shadow(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, mock_shadow, tmp_path
):
    """Default (decide_shadow=False) -> run_shadow untouched, post_summary gets shadow=None."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "opened")
    assert settings.decide_shadow is False

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_shadow.assert_not_called()
    mock_post.assert_called_once_with(1, [], mock_rel.return_value, mock_feas.return_value, None)


@patch("src.app.run_shadow")
@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "low",
        "reasoning": "",
        "estimated_effort": "hours",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 8, "category": "bug", "irrelevant": False, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_decide_shadow_on_calls_run_shadow_and_passes_result(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, mock_shadow, tmp_path
):
    """decide_shadow=True -> run_shadow(title, body) is called and its result forwarded."""
    # Arrange
    mock_shadow.return_value = {
        "relevance_relevant": {"value": True, "probability": 0.9, "band": "act"}
    }
    settings = _write_event(tmp_path, "issues", "opened", title="T", body="B", decide_shadow=True)

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_shadow.assert_called_once_with("T", "B")
    mock_post.assert_called_once_with(
        1, [], mock_rel.return_value, mock_feas.return_value, mock_shadow.return_value
    )


@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={
        "feasibility": "yes",
        "complexity": "low",
        "reasoning": "",
        "estimated_effort": "hours",
    },
)
@patch(
    "src.app.score_relevance",
    return_value={"score": 8, "category": "bug", "irrelevant": False, "reasoning": ""},
)
@patch("src.app.find_duplicates", return_value=[])
def test_main_dispatches_reopened_issue(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, tmp_path
):
    """Reopened issue is triaged again (consumers subscribe to `reopened`)."""
    # Arrange
    settings = _write_event(tmp_path, "issues", "reopened")

    # Act
    with patch("config.settings", settings):
        main()

    # Assert
    mock_dup.assert_called_once()
    mock_post.assert_called_once()


# ---------------------------------------------------------------------------
# Author gate: only allowed associations are triaged
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("association", ["NONE", "CONTRIBUTOR", "FIRST_TIMER", None])
@patch("src.app.post_summary")
@patch("src.app.score_relevance")
@patch("src.app.find_duplicates")
def test_main_skips_disallowed_author(mock_dup, mock_rel, mock_post, association, tmp_path, capsys):
    """By default other authors, or a missing association, are skipped with a notice."""
    settings = _write_event(tmp_path, "issues", "opened", association=association)

    with patch("config.settings", settings):
        main()

    mock_dup.assert_not_called()
    mock_rel.assert_not_called()
    mock_post.assert_not_called()
    assert "::notice::" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("association", "allowed"),
    [
        ("OWNER", None),
        ("MEMBER", None),
        ("COLLABORATOR", None),
        ("NONE", "owner, none"),
    ],
)
@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={"feasibility": "yes", "complexity": "high"},
)
@patch("src.app.score_relevance", return_value={"score": 8, "category": "bug"})
@patch("src.app.find_duplicates", return_value=[])
def test_main_triages_allowed_author(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, association, allowed, tmp_path
):
    """Default associations, and ones a caller adds, are triaged."""
    extra = {} if allowed is None else {"allowed_associations": allowed}
    settings = _write_event(tmp_path, "issues", "opened", association=association, **extra)

    with patch("config.settings", settings):
        main()

    mock_post.assert_called_once()


@patch("src.app.post_summary")
@patch("src.app.apply_labels")
@patch(
    "src.app.analyze_feasibility",
    return_value={"feasibility": "yes", "complexity": "high"},
)
@patch("src.app.score_relevance", return_value={"score": 8, "category": "bug"})
@patch("src.app.find_duplicates", return_value=[])
def test_main_passes_empty_string_for_null_body(
    mock_dup, mock_rel, mock_feas, mock_labels, mock_post, tmp_path
):
    """GitHub sends `"body": null` for an empty issue; prompts get an empty string."""
    settings = _write_event(tmp_path, "issues", "opened", body=None)

    with patch("config.settings", settings):
        main()

    mock_rel.assert_called_once_with("Test", "")


@patch("src.app.find_duplicates")
def test_main_empty_allowed_associations_skips_everyone(mock_dup, tmp_path):
    """An empty input fails closed: even the owner is skipped."""
    settings = _write_event(tmp_path, "issues", "opened", allowed_associations="")

    with patch("config.settings", settings):
        main()

    mock_dup.assert_not_called()
