"""Score issue relevance against repo scope via LLM."""

import json
from pathlib import Path

from issue_text import UNTRUSTED_NOTE, fence_issue
from llm import call_llm

CATEGORIES = ("bug", "documentation", "feature", "enhancement", "needs discussion", "invalid")


def score_relevance(title: str, body: str) -> dict:
    """Score how relevant an issue is to the repository scope.

    Returns dict with keys: score (1-10), category, irrelevant (bool), reasoning.
    """
    context = _load_repo_context()
    system_prompt = (
        "You are an issue triage assistant. Score the relevance of a GitHub issue "
        "to the repository scope. Respond with valid JSON only, no markdown.\n"
        "Fields: score (1-10), category (one of: bug, documentation, feature, "
        "enhancement, needs discussion, invalid), irrelevant (bool, true if "
        "score <= 3), reasoning (one sentence).\n"
        f"{UNTRUSTED_NOTE}"
    )
    user_prompt = (
        f"Repository context:\n{context}\n\n"
        f"{fence_issue(title, body)}\n\n"
        "Score this issue's relevance."
    )

    response = call_llm(system_prompt, user_prompt)
    return _parse_response(response)


def _load_repo_context() -> str:
    """Load README.md and the agent instructions if present for repo scope context.

    The instructions are CLAUDE.md, or AGENTS.md when there is no CLAUDE.md
    (as Claude Code does). AGENTS.md is also read when CLAUDE.md imports it
    with an ``@AGENTS.md`` line.
    """
    names = ["README.md"]
    claude_md = Path("CLAUDE.md")
    if claude_md.exists():
        names.append("CLAUDE.md")
        lines = claude_md.read_text(encoding="utf-8").splitlines()
        if "@AGENTS.md" in (line.strip() for line in lines):
            names.append("AGENTS.md")
    else:
        names.append("AGENTS.md")

    parts = []
    for name in names:
        path = Path(name)
        if path.exists():
            content = path.read_text(encoding="utf-8")[:2000]
            parts.append(f"--- {name} ---\n{content}")
    return "\n\n".join(parts) if parts else "No repository context files found."


def _parse_response(response: str) -> dict:
    """Parse LLM JSON response with fallback defaults."""
    try:
        data = json.loads(response)
        category = data.get("category", "needs discussion")
        if category not in CATEGORIES:
            category = "needs discussion"
        return {
            "score": int(data.get("score", 5)),
            "category": category,
            "irrelevant": bool(data.get("irrelevant", False)),
            "reasoning": data.get("reasoning", ""),
        }
    except (json.JSONDecodeError, ValueError):
        return {
            "score": 5,
            "category": "needs discussion",
            "irrelevant": False,
            "reasoning": "Failed to parse LLM response",
        }
