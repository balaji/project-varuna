"""Deterministic priority-ordered discovery of a changeset's intended goal text."""

from __future__ import annotations

import re
from pathlib import Path

from varuna.models.diff_schema import ChangesetMetadata, GoalSource

NOISE_COMMIT_PATTERN = re.compile(
    r"^(wip|fixup!?|squash!?|lint|ruff|format|formatting|typo|chore:\s*lint|merge\s+branch\b|merge\s+pull\s+request\b)\s*$",
    re.IGNORECASE,
)


def discover_changeset_goal(
    changeset: ChangesetMetadata,
    explicit_goal: str | None = None,
    goal_file: Path | None = None,
) -> tuple[str, GoalSource]:
    """
    Resolve the changeset's intended goal in strict priority order:
    1. `--goal` CLI text
    2. `--goal-file` markdown/text file
    3. `--pr` title + body metadata
    4. Meaningful commit messages in `base..head`
    5. Empty (`GoalSource.NONE`)
    """
    if explicit_goal and explicit_goal.strip():
        return explicit_goal.strip(), GoalSource.CLI_FLAG

    if goal_file and goal_file.is_file():
        content = goal_file.read_text(encoding="utf-8", errors="replace").strip()
        if content:
            return content[:4000], GoalSource.GOAL_FILE

    if changeset.pr_title.strip() or changeset.pr_body.strip():
        combined = f"{changeset.pr_title.strip()}\n\n{changeset.pr_body.strip()}".strip()
        return combined[:4000], GoalSource.PULL_REQUEST

    meaningful_commits = _meaningful_commit_messages(changeset)
    if meaningful_commits:
        return "\n".join(f"- {m}" for m in meaningful_commits)[:4000], GoalSource.COMMIT_MESSAGES

    return "", GoalSource.NONE


def _meaningful_commit_messages(changeset: ChangesetMetadata) -> list[str]:
    """Return commit messages in the range, skipping trivially short or noise-only subjects."""
    meaningful_commits: list[str] = []
    for c in changeset.commits:
        subj = c.subject.strip()
        body = c.body.strip()
        if len(subj) < 6 and not body:
            continue
        if NOISE_COMMIT_PATTERN.match(subj) and not body:
            continue
        if subj.lower().startswith("merge pull request") and body:
            meaningful_commits.append(body)
        elif body:
            meaningful_commits.append(f"{subj}: {body}")
        else:
            meaningful_commits.append(subj)
    return meaningful_commits
