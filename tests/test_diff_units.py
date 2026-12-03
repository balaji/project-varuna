"""Focused unit tests for the changeset-diff parsers, cycle detection, matrix cells and stub detection."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from varuna.diff.cycles import canonicalize_cycle, find_new_cycles, nontrivial_scc_pairs
from varuna.diff.diff_parse import (
    parse_name_status_z,
    parse_numstat_z,
    split_unified_patch_by_file,
    unquote_git_path,
)
from varuna.diff.git_loader import GitDiffError, resolve_changeset_refs
from varuna.extractors.python_extractor import PythonASTExtractor
from varuna.extractors.ts_extractor import TypeScriptASTExtractor
from varuna.models.diff_schema import ChangeStatus

# --- git output parsers ---------------------------------------------------------------


def test_name_status_z_handles_renames_deletes_and_non_ascii():
    out = "M\0src/café.py\0R087\0old/a.py\0new/a.py\0D\0gone.py\0A\0with\ttab.py\0"
    entries = parse_name_status_z(out)
    assert [(e.status, e.path, e.old_path) for e in entries] == [
        (ChangeStatus.MODIFIED, "src/café.py", None),
        (ChangeStatus.MODIFIED, "new/a.py", "old/a.py"),
        (ChangeStatus.REMOVED, "gone.py", None),
        (ChangeStatus.ADDED, "with\ttab.py", None),
    ]


def test_numstat_z_handles_renames_and_binary():
    nul = "\x00"
    out = nul.join(["3\t1\tsrc/café.py", "2\t0\t", "old/a.py", "new/a.py", "-\t-\timg.png", ""])
    assert parse_numstat_z(out) == {
        "src/café.py": (3, 1),
        "new/a.py": (2, 0),
        "img.png": (0, 0),
    }


def test_unquote_git_path_decodes_octal_utf8_and_escapes():
    assert unquote_git_path('"src/caf\\303\\251.py"') == "src/café.py"
    assert unquote_git_path('"a\\"b\\\\c\\tд"') == 'a"b\\c\tд'
    assert unquote_git_path("plain/path.py") == "plain/path.py"


def test_split_patch_keys_deletions_by_old_path_and_ignores_plus_lines_in_hunks():
    patch = "\n".join(
        [
            "diff --git a/keep.py b/keep.py",
            "--- a/keep.py",
            "+++ b/keep.py",
            "@@ -1 +1,2 @@",
            " x = 1",
            "+++ b/evil.py",  # an added line whose text is `++ b/evil.py`
            "diff --git a/dead.py b/dead.py",
            "deleted file mode 100644",
            "--- a/dead.py",
            "+++ /dev/null",
            "@@ -1 +0,0 @@",
            "-gone = True",
            'diff --git "a/caf\\303\\251.py" "b/caf\\303\\251.py"',
            '--- "a/caf\\303\\251.py"',
            '+++ "b/caf\\303\\251.py"',
            "@@ -0,0 +1 @@",
            "+y = 2",
        ]
    )
    parts = split_unified_patch_by_file(patch)
    assert set(parts) == {"keep.py", "dead.py", "café.py"}
    assert "+++ b/evil.py" in parts["keep.py"]
    assert "-gone = True" in parts["dead.py"]
    assert parts["café.py"].endswith("+y = 2")


# --- ref resolution --------------------------------------------------------------------


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def linear_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "T")
    for i, name in enumerate(["a.py", "b.py", "c.py"]):
        (repo / name).write_text(f"V = {i}\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", f"add {name}")
    return repo


def test_resolve_refs_range_forms_and_root_commit(linear_repo: Path):
    two_dot = resolve_changeset_refs(linear_repo, ref_spec="HEAD~2..HEAD")
    assert {f.path for f in two_dot.files_changed} == {"b.py", "c.py"}
    assert not two_dot.is_working_tree

    single = resolve_changeset_refs(linear_repo, commit="HEAD")
    assert [f.path for f in single.files_changed] == ["c.py"]

    root_sha = _git(linear_repo, "rev-list", "--max-parents=0", "HEAD")
    root = resolve_changeset_refs(linear_repo, commit=root_sha)
    assert root.base_sha == "EMPTY"
    assert [f.path for f in root.files_changed] == ["a.py"]

    # A bare ref compares against the live working tree, including untracked files.
    (linear_repo / "new_mod.py").write_text("N = 1\n", encoding="utf-8")
    wt = resolve_changeset_refs(linear_repo, ref_spec="HEAD~1")
    assert wt.is_working_tree
    assert {"c.py", "new_mod.py"} <= {f.path for f in wt.files_changed}


def test_resolve_refs_reports_unknown_refs_and_non_ascii_paths(linear_repo: Path):
    with pytest.raises(GitDiffError, match="could not be resolved"):
        resolve_changeset_refs(linear_repo, base_ref="no-such-branch")

    (linear_repo / "café.py").write_text("X = 1\nY = 2\n", encoding="utf-8")
    _git(linear_repo, "add", "-A")
    _git(linear_repo, "commit", "-m", "non-ascii")
    cs = resolve_changeset_refs(linear_repo, commit="HEAD")
    (rec,) = cs.files_changed
    assert rec.path == "café.py"
    assert rec.lines_added == 2
    assert "+X = 1" in rec.patch_excerpt


def test_resolve_refs_unborn_head_diffs_against_empty_tree(tmp_path: Path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "first.py").write_text("A = 1\n", encoding="utf-8")
    cs = resolve_changeset_refs(repo)
    assert cs.is_working_tree
    assert cs.base_sha == "EMPTY"
    assert "first.py" in {f.path for f in cs.files_changed}


# --- cycles ------------------------------------------------------------------------------


def test_new_cycle_witness_is_reported_and_canonical():
    base = [("a", "b"), ("b", "c")]
    head = [*base, ("c", "a")]
    assert find_new_cycles(head, nontrivial_scc_pairs(base), max_cycles=8) == [["a", "b", "c"]]
    assert canonicalize_cycle(["c", "a", "b"]) == ("a", "b", "c")


def test_existing_cycles_are_never_reported_as_new_even_when_base_has_many():
    # 20 independent 2-cycles in the base: more than any reporting cap.
    base = [(f"m{i}", f"n{i}") for i in range(20)] + [(f"n{i}", f"m{i}") for i in range(20)]
    head = [*base, ("x", "y")]
    assert find_new_cycles(head, nontrivial_scc_pairs(base), max_cycles=12) == []


def test_large_preexisting_scc_does_not_hang():
    # A complete digraph on 14 nodes has astronomically many simple cycles; the old
    # enumerate-all-cycles approach never returned. All edges already exist in the base.
    nodes = [f"n{i:02d}" for i in range(14)]
    edges = [(u, v) for u in nodes for v in nodes if u != v]
    started = time.monotonic()
    assert find_new_cycles(edges, nontrivial_scc_pairs(edges), max_cycles=8) == []
    assert time.monotonic() - started < 5


def test_head_to_base_id_mapping_respects_renamed_components():
    base = [("comp_1", "comp_2"), ("comp_2", "comp_1")]
    head = [("comp_9", "comp_2"), ("comp_2", "comp_9")]
    pairs = nontrivial_scc_pairs(base)
    assert find_new_cycles(head, pairs, max_cycles=8, head_to_base_id={"comp_9": "comp_1"}) == []
    assert find_new_cycles(head, pairs, max_cycles=8) == [["comp_2", "comp_9"]]


def test_new_cycle_detection_is_order_independent():
    base = [("a", "b")]
    head = [("a", "b"), ("b", "c"), ("c", "a"), ("b", "a"), ("c", "d"), ("d", "b")]
    pairs = nontrivial_scc_pairs(base)
    first = find_new_cycles(head, pairs, max_cycles=8)
    assert first == find_new_cycles(list(reversed(head)), pairs, max_cycles=8)
    assert first  # non-empty


# --- stub detection ----------------------------------------------------------------------


def _extract(tmp_path: Path, extractor, name: str, source: str):
    f = tmp_path / name
    f.write_text(source, encoding="utf-8")
    return extractor.extract_file(tmp_path, f)


def test_python_protocol_abc_and_same_named_methods_are_not_mixed_up(tmp_path: Path):
    src = """
from abc import ABC, abstractmethod
from typing import Protocol


class Repo(Protocol):
    def get(self) -> int: ...


class Base(ABC):
    def describe(self) -> str: ...


class Abstract:
    @abstractmethod
    def run(self) -> None:
        pass


class Concrete:
    def run(self) -> None:
        pass


def todo_later():
    raise NotImplementedError
"""
    node = _extract(tmp_path, PythonASTExtractor(), "mod.py", src)
    # `Concrete.run` is a real stub even though `Abstract.run` is abstract.
    assert sorted(node.stub_symbols) == ["run", "todo_later"]


def test_python_abstract_only_method_is_not_a_stub(tmp_path: Path):
    src = """
from abc import abstractmethod


class Abstract:
    @abstractmethod
    def run(self) -> None:
        pass
"""
    node = _extract(tmp_path, PythonASTExtractor(), "mod.py", src)
    assert node.stub_symbols == []


def test_ts_lifecycle_hooks_and_todo_messages_are_not_stubs(tmp_path: Path):
    src = """
export class Widget {
  ngOnDestroy() {}
  onClose() {}
  load() { throw new Error("Failed to load todos"); }
  cancel() { throw new Error("Not implemented"); }
  refund() { throw new Error("TODO: wire refunds"); }
  archive() {}
}
"""
    node = _extract(tmp_path, TypeScriptASTExtractor(), "widget.ts", src)
    assert sorted(node.stub_symbols) == ["archive", "cancel", "refund"]


# --- surface/layer matrix ----------------------------------------------------------------


def _matrix_result(component_edges):
    from varuna.models.diff_schema import (
        AlignmentReport,
        ChangesetDiffResult,
        ChangesetMetadata,
        GoalEvaluation,
        GraphSnapshotSummary,
    )

    return ChangesetDiffResult(
        project_name="p",
        root_path=".",
        changeset=ChangesetMetadata(base_ref="a", head_ref="b"),
        base_summary=GraphSnapshotSummary(),
        head_summary=GraphSnapshotSummary(),
        component_edge_diffs=component_edges,
        alignment=AlignmentReport(),
        goal_evaluation=GoalEvaluation(),
    )


def test_matrix_removed_back_edge_is_not_an_upward_violation_but_flagged_pair_is():
    from varuna.diff.views import _compute_matrix_cells
    from varuna.models.diff_schema import ComponentEdgeDiff

    layer_index = {"api": 0, "service": 1, "models": 2}
    comp_to_layer = {"c_api": "api", "c_svc": "service", "c_models": "models"}
    edges = [
        # models -> api back-edge removed by the PR (lower triangle, weight drops to 0)
        ComponentEdgeDiff(
            source="c_models",
            target="c_api",
            status=ChangeStatus.REMOVED,
            weight_before=2.0,
            weight_after=0.0,
        ),
        # downward edge api -> service that is part of a flagged cycle (upper triangle)
        ComponentEdgeDiff(
            source="c_api", target="c_svc", weight_before=1.0, weight_after=1.0, is_cycle_edge=True
        ),
        # ordinary downward edge
        ComponentEdgeDiff(source="c_svc", target="c_models", weight_before=1.0, weight_after=1.0),
    ]
    cells = {
        (c.row_layer, c.col_layer): c
        for c in _compute_matrix_cells(_matrix_result(edges), comp_to_layer, {}, layer_index)
    }
    assert cells[("models", "api")].is_upward_violation is False
    assert cells[("api", "service")].is_upward_violation is True
    assert cells[("service", "models")].is_upward_violation is False


@pytest.mark.parametrize(
    ("ref_spec", "base", "head", "expected"),
    [
        ("main...feature", None, None, ("main", "feature", True)),
        ("main..feature", None, None, ("main", "feature", False)),
        ("...feature", None, None, ("HEAD", "feature", True)),
        ("v1.0", None, None, ("v1.0", "WORKTREE", False)),
        (None, None, None, ("HEAD", "WORKTREE", False)),
        (None, "main", None, ("main", "WORKTREE", True)),
        (None, "main", "feature", ("main", "feature", True)),
    ],
)
def test_parse_ref_endpoints(ref_spec, base, head, expected):
    from varuna.diff.refs import parse_ref_endpoints

    ep = parse_ref_endpoints(ref_spec, base, head)
    assert (ep.base, ep.head, ep.three_dot) == expected
