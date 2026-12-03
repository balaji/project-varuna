"""Pure parsing of changeset ref arguments (`A..B`, `A...B`, `--base`/`--head`). No git I/O."""

from __future__ import annotations

from dataclasses import dataclass

WORKTREE_SENTINEL = "WORKTREE"


@dataclass(frozen=True)
class RefEndpoints:
    base: str
    head: str
    three_dot: bool = False


def parse_ref_endpoints(
    ref_spec: str | None, base_ref: str | None, head_ref: str | None
) -> RefEndpoints:
    """Turn CLI ref arguments into (base, head, use-merge-base) without touching git.

    `A...B` and an explicit/PR-derived base (e.g. `--base main`) diff from the merge-base,
    as GitHub does, so commits that landed on the base after the branch was cut are not
    reported as reverted. `A..B` is a plain two-dot diff; a single ref compares against the
    live working tree.
    """
    if ref_spec:
        if "..." in ref_spec:
            left, right = ref_spec.split("...", 1)
            return RefEndpoints(left.strip() or "HEAD", right.strip() or "HEAD", three_dot=True)
        if ".." in ref_spec:
            left, right = ref_spec.split("..", 1)
            return RefEndpoints(left.strip() or "HEAD", right.strip() or "HEAD")
        return RefEndpoints(ref_spec.strip(), WORKTREE_SENTINEL)
    base = base_ref or "HEAD"
    return RefEndpoints(base, head_ref or WORKTREE_SENTINEL, three_dot=base != "HEAD")
