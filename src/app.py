"""Main entry point for AI issue triage action."""

import json
import sys

import config
from comment import post_failure, post_summary
from decide_shadow import run_shadow
from duplicates import find_duplicates
from errors import TriageFailureError
from feasibility import analyze_feasibility
from labels import apply_labels
from relevance import score_relevance


def main() -> None:
    """Read GitHub event payload and dispatch to triage pipeline."""
    event_name = config.settings.github_event_name
    event_path = config.settings.github_event_path

    if event_name != "issues":
        print(f"Skipping non-issue event: {event_name}")
        return

    if not event_path:
        print("::error::GITHUB_EVENT_PATH not set")
        sys.exit(1)

    with open(event_path) as f:
        event = json.load(f)

    action = event.get("action", "")
    if action not in ("opened", "edited", "reopened", "labeled"):
        print(f"Skipping issue action: {action}")
        return

    issue = event.get("issue", {})
    issue_number = issue.get("number")
    # The payload carries null, not an absent key, for an empty body.
    title = issue.get("title") or ""
    body = issue.get("body") or ""

    if not issue_number:
        print("::error::Could not read issue number from event payload")
        sys.exit(1)

    # Author gate: before any gh or LLM call. A missing association is skipped
    # unless UNKNOWN is in allowed-associations.
    association = issue.get("author_association") or "unknown"
    allowed = {a.strip().upper() for a in config.settings.allowed_associations.split(",")}
    if association.upper() not in allowed:
        print(
            f"::notice::Skipping issue #{issue_number}: author association "
            f"'{association}' is not in allowed-associations"
        )
        return

    print(f"Triaging issue #{issue_number}: {title}")

    try:
        labels: list[str] = []

        # Step 1: Duplicate detection
        duplicates = find_duplicates(title, body, issue_number=issue_number)
        if duplicates:
            top = duplicates[0]
            print(f"Potential duplicate: #{top['number']} (score: {top['score']:.2f})")
            labels.append("duplicate")

        # Step 2: Relevance scoring
        relevance = score_relevance(title, body)
        print(f"Relevance score: {relevance['score']}")
        if relevance.get("irrelevant"):
            labels.append("invalid")

        # Step 3: Feasibility analysis
        feasibility = analyze_feasibility(title, body)
        feas = feasibility["feasibility"]
        cx = feasibility["complexity"]
        print(f"Feasibility: {feas} / Complexity: {cx}")
        if feasibility["feasibility"] == "yes" and feasibility["complexity"] == "low":
            labels.append("good first issue")

        # Step 4: Category labeling — suppressed when issue is out-of-scope
        category = relevance.get("category", "")
        valid_categories = ("bug", "documentation", "feature", "enhancement", "needs discussion")
        if not relevance.get("irrelevant") and category in valid_categories:
            labels.append(category)

        # Step 5: Apply labels
        if labels:
            apply_labels(issue_number, labels)
            print(f"Applied labels: {labels}")
        else:
            print("No labels to apply")

        # Step 6: decide() shadow triage — opt-in calibration only, never
        # affects labels; None (default) leaves post_summary's output
        # byte-identical to before this feature existed.
        shadow = run_shadow(title, body) if config.settings.decide_shadow else None

        # Step 7: Post sticky analysis summary comment
        post_summary(issue_number, duplicates, relevance, feasibility, shadow)

    except TriageFailureError as e:
        post_failure(issue_number, e.failure)
        sys.exit(1)


if __name__ == "__main__":
    main()
