"""Git snapshot extractor and changeset metadata loader for `varuna diff`."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from varuna.diff.diff_parse import (
    parse_name_status_z,
    parse_numstat_z,
    split_unified_patch_by_file,
)
from varuna.diff.refs import WORKTREE_SENTINEL, RefEndpoints, parse_ref_endpoints
from varuna.extractors.registry import DEFAULT_EXCLUDED_DIRS
from varuna.models.diff_schema import (
    ChangesetMetadata,
    ChangeStatus,
    CommitRecord,
    FileDiffRecord,
)

logger = logging.getLogger(__name__)

RELEVANT_SNAPSHOT_SUFFIXES: set[str] = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".rb",
    ".yaml",
    ".yml",
    ".json",
    ".toml",
    ".txt",
}
RELEVANT_SNAPSHOT_FILENAMES: set[str] = {
    "Gemfile",
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    ".varuna.yaml",
    ".varuna.yml",
}

MAX_PATCH_EXCERPT_CHARS = 1800


class GitDiffError(RuntimeError):
    """Raised when git refs or repository state cannot be resolved."""


def _run_git(
    repo_root: Path, args: list[str], check: bool = True
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and proc.returncode != 0:
        stderr = proc.stderr.strip() or proc.stdout.strip()
        raise GitDiffError(f"Git command `git {' '.join(args)}` failed: {stderr}")
    return proc


@dataclass(frozen=True)
class _PrInfo:
    number: int | None = None
    title: str = ""
    body: str = ""
    url: str = ""


def _apply_pr_metadata(
    repo_root: Path,
    pr: str,
    *,
    ref_spec: str | None,
    base_ref: str | None,
    head_ref: str | None,
) -> tuple[_PrInfo, str | None, str | None]:
    """Fetch PR metadata via `gh` and fill in base/head refs the caller did not give."""
    pr_meta = _fetch_gh_pr_metadata(repo_root, pr)
    if not pr_meta:
        return _PrInfo(), base_ref, head_ref
    raw_num = pr_meta.get("number")
    info = _PrInfo(
        number=raw_num if isinstance(raw_num, int) else None,
        title=str(pr_meta.get("title") or ""),
        body=str(pr_meta.get("body") or ""),
        url=str(pr_meta.get("url") or ""),
    )
    if not ref_spec and not base_ref and pr_meta.get("baseRefName"):
        base_ref = str(pr_meta["baseRefName"])
    if not ref_spec and not head_ref and pr_meta.get("headRefName"):
        candidate_head = str(pr_meta["headRefName"])
        if _git_ref_exists(repo_root, candidate_head):
            head_ref = candidate_head
    return info, base_ref, head_ref


def _validate_and_anchor_base(
    repo_root: Path, endpoints: RefEndpoints, is_working_tree: bool
) -> str:
    """Check both refs exist and return the base to diff from (the merge-base when asked)."""
    base, head = endpoints.base, endpoints.head
    if base != "EMPTY" and not _git_ref_exists(repo_root, base):
        # Unborn HEAD in a brand-new repo before its first commit
        if base != "HEAD":
            raise GitDiffError(f"Base git reference '{base}' could not be resolved.")
        base = "EMPTY"

    if not is_working_tree and not _git_ref_exists(repo_root, head):
        raise GitDiffError(f"Head git reference '{head}' could not be resolved.")

    if endpoints.three_dot and base != "EMPTY":
        target_for_mb = "HEAD" if is_working_tree else head
        if _git_ref_exists(repo_root, target_for_mb):
            mb = _run_git(repo_root, ["merge-base", base, target_for_mb], check=False)
            if mb.returncode == 0 and mb.stdout.strip():
                base = mb.stdout.strip()
    return base


def resolve_changeset_refs(
    repo_root: Path,
    ref_spec: str | None = None,
    base_ref: str | None = None,
    head_ref: str | None = None,
    commit: str | None = None,
    pr: str | None = None,
) -> ChangesetMetadata:
    """
    Resolve changeset endpoints (`base` and `head`), PR metadata (if `--pr` is supplied),
    commit history in range, and file-level line churn + diff excerpts.
    """
    check_repo = _run_git(repo_root, ["rev-parse", "--is-inside-work-tree"], check=False)
    if check_repo.returncode != 0:
        raise GitDiffError(f"Directory '{repo_root}' is not inside a Git repository.")

    pr_info = _PrInfo()
    if pr:
        pr_info, base_ref, head_ref = _apply_pr_metadata(
            repo_root, pr, ref_spec=ref_spec, base_ref=base_ref, head_ref=head_ref
        )

    if commit:
        parent_candidate = f"{commit}~1"
        endpoints = RefEndpoints(
            base=parent_candidate if _git_ref_exists(repo_root, parent_candidate) else "EMPTY",
            head=commit,
        )
    else:
        endpoints = parse_ref_endpoints(ref_spec, base_ref, head_ref)

    resolved_head = endpoints.head
    is_working_tree = resolved_head == WORKTREE_SENTINEL
    resolved_base = _validate_and_anchor_base(repo_root, endpoints, is_working_tree)

    base_sha = _resolve_sha(repo_root, resolved_base) if resolved_base != "EMPTY" else "0000000"
    head_sha = WORKTREE_SENTINEL if is_working_tree else _resolve_sha(repo_root, resolved_head)

    commits = _collect_commits(repo_root, resolved_base, resolved_head, is_working_tree)
    files_changed = _collect_file_diffs(repo_root, resolved_base, resolved_head, is_working_tree)

    total_added = sum(f.lines_added for f in files_changed)
    total_removed = sum(f.lines_removed for f in files_changed)

    return ChangesetMetadata(
        base_ref=resolved_base,
        head_ref=resolved_head,
        base_sha=base_sha[:12] if base_sha != "0000000" else "EMPTY",
        head_sha=head_sha[:12] if head_sha != WORKTREE_SENTINEL else WORKTREE_SENTINEL,
        is_working_tree=is_working_tree,
        commits=commits,
        pr_number=pr_info.number,
        pr_title=pr_info.title,
        pr_body=pr_info.body,
        pr_url=pr_info.url,
        files_changed=files_changed,
        total_lines_added=total_added,
        total_lines_removed=total_removed,
    )


@contextmanager
def materialize_git_snapshot(repo_root: Path, git_ref: str) -> Generator[Path, None, None]:
    """
    Yield a filesystem Path representing `git_ref`:
    - If `git_ref == WORKTREE`, yields `repo_root` directly (zero copy).
    - If `git_ref == EMPTY`, yields an empty TemporaryDirectory.
    - Otherwise, extracts relevant source, spec, manifest, and policy blobs from `git_ref`
      using a single streaming `git cat-file --batch` call into an ephemeral directory.
    """
    if git_ref == WORKTREE_SENTINEL:
        yield repo_root
        return

    with tempfile.TemporaryDirectory(prefix="varuna_snap_") as tmp_dir_str:
        tmp_root = Path(tmp_dir_str)
        if git_ref == "EMPTY":
            yield tmp_root
            return

        ls_proc = subprocess.run(
            ["git", "ls-tree", "-r", "-z", git_ref],
            cwd=repo_root,
            capture_output=True,
            check=False,
        )
        if ls_proc.returncode != 0:
            stderr = ls_proc.stderr.decode("utf-8", errors="replace").strip()
            raise GitDiffError(f"Failed to list git tree for '{git_ref}': {stderr}")

        entries_to_fetch: list[tuple[str, str]] = []
        for raw_entry in ls_proc.stdout.split(b"\x00"):
            if not raw_entry or b"\t" not in raw_entry:
                continue
            header_bytes, path_bytes = raw_entry.split(b"\t", 1)
            rel_posix = path_bytes.decode("utf-8", errors="replace")
            header_parts = header_bytes.decode("ascii", errors="replace").split()
            if len(header_parts) < 3 or header_parts[1] != "blob":
                continue
            blob_sha = header_parts[2]
            if _should_materialize_path(rel_posix):
                entries_to_fetch.append((blob_sha, rel_posix))

        if entries_to_fetch:
            _extract_blobs_batch(repo_root, tmp_root, entries_to_fetch)

        logger.debug(
            "Materialized %d source/manifest files from git ref '%s' into %s",
            len(entries_to_fetch),
            git_ref,
            tmp_root,
        )
        yield tmp_root


def _is_generated_doc_or_artifact(rel_posix: str) -> bool:
    parts = [p.lower() for p in rel_posix.split("/")]
    fname = parts[-1]
    if parts[0] in ("docs", "doc") and fname.endswith(
        (".json", ".html", ".svg", ".png", ".c4", ".dsl", ".md")
    ):
        return True
    return fname in (
        "varuna-diff.json",
        "varuna-diff.html",
        "varuna-diff.md",
        "varuna-graph.json",
        "varuna-report.md",
        "architecture.c4",
        "architecture-diff.c4",
        "workspace.dsl",
        "workspace.json",
    )


def _should_materialize_path(rel_posix: str) -> bool:
    parts = rel_posix.split("/")
    filename = parts[-1]
    if any(p in DEFAULT_EXCLUDED_DIRS for p in parts[:-1]):
        return False
    if filename in RELEVANT_SNAPSHOT_FILENAMES:
        return True
    if any(p.startswith(".") for p in parts[:-1]):
        return False
    suffix = Path(filename).suffix.lower()
    return suffix in RELEVANT_SNAPSHOT_SUFFIXES


def _extract_blobs_batch(
    repo_root: Path,
    dest_root: Path,
    entries: list[tuple[str, str]],
) -> None:
    stdin_payload = "".join(f"{sha}\n" for sha, _ in entries).encode("ascii")
    proc = subprocess.Popen(
        ["git", "cat-file", "--batch"],
        cwd=repo_root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = proc.communicate(input=stdin_payload)
    if proc.returncode != 0:
        err = stderr_bytes.decode("utf-8", errors="replace").strip()
        raise GitDiffError(f"`git cat-file --batch` failed: {err}")

    offset = 0
    total_len = len(stdout_bytes)
    dest_resolved = dest_root.resolve()
    for _, rel_posix in entries:
        nl_idx = stdout_bytes.find(b"\n", offset)
        if nl_idx == -1:
            break
        header_line = stdout_bytes[offset:nl_idx].decode("ascii", errors="replace")
        offset = nl_idx + 1
        h_parts = header_line.split()
        if len(h_parts) < 3 or h_parts[1] == "missing":
            continue
        size = int(h_parts[2])
        end_content = min(offset + size, total_len)
        blob_bytes = stdout_bytes[offset:end_content]
        # Skip trailing newline emitted by cat-file --batch after each object
        offset = end_content + (
            1
            if end_content < total_len and stdout_bytes[end_content : end_content + 1] == b"\n"
            else 0
        )

        target_file = (dest_root / Path(rel_posix)).resolve()
        # Tree paths come from the (possibly untrusted) repo; never write outside dest_root.
        if "\\" in rel_posix or not target_file.is_relative_to(dest_resolved):
            logger.warning("Skipping snapshot entry with unsafe path: %r", rel_posix)
            continue
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_bytes(blob_bytes)


def _git_ref_exists(repo_root: Path, ref: str) -> bool:
    proc = _run_git(
        repo_root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], check=False
    )
    return proc.returncode == 0


def _resolve_sha(repo_root: Path, ref: str) -> str:
    proc = _run_git(repo_root, ["rev-parse", ref], check=True)
    return proc.stdout.strip()


def _fetch_gh_pr_metadata(repo_root: Path, pr: str) -> dict[str, object] | None:
    try:
        proc = subprocess.run(
            [
                "gh",
                "pr",
                "view",
                pr,
                "--json",
                "number,title,body,url,baseRefName,headRefName",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12,
            check=False,
        )
        if proc.returncode != 0:
            logger.warning(
                "Could not fetch PR metadata via `gh pr view %s`: %s", pr, proc.stderr.strip()
            )
            return None
        data = json.loads(proc.stdout)
        return data if isinstance(data, dict) else None
    except FileNotFoundError:
        logger.warning("`gh` CLI not installed; skipping automatic PR metadata fetch for '%s'.", pr)
        return None
    except Exception as exc:
        logger.warning("Failed to parse `gh pr view` output for '%s': %s", pr, exc)
        return None


def _collect_commits(
    repo_root: Path,
    base_ref: str,
    head_ref: str,
    is_working_tree: bool,
) -> list[CommitRecord]:
    target = "HEAD" if is_working_tree else head_ref
    if not _git_ref_exists(repo_root, target):
        return []

    rev_range = target if base_ref == "EMPTY" else f"{base_ref}..{target}"
    if base_ref == target:
        return []

    proc = _run_git(
        repo_root,
        ["log", "--reverse", "--format=%H%x1f%s%x1f%b%x1e", rev_range],
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []

    records: list[CommitRecord] = []
    for raw_rec in proc.stdout.split("\x1e"):
        cleaned = raw_rec.strip()
        if not cleaned:
            continue
        fields = cleaned.split("\x1f")
        if len(fields) >= 2:
            records.append(
                CommitRecord(
                    sha=fields[0].strip()[:12],
                    subject=fields[1].strip(),
                    body=fields[2].strip() if len(fields) >= 3 else "",
                )
            )
    return records


def _collect_file_diffs(
    repo_root: Path,
    base_ref: str,
    head_ref: str,
    is_working_tree: bool,
) -> list[FileDiffRecord]:
    records_by_path: dict[str, FileDiffRecord] = {}

    if base_ref == "EMPTY":
        # Diff against git's canonical empty tree hash
        empty_tree = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        diff_args = [empty_tree] if is_working_tree else [empty_tree, head_ref]
    else:
        diff_args = [base_ref] if is_working_tree else [base_ref, head_ref]

    ns_proc = _run_git(repo_root, ["diff", "--name-status", "-z", "-M", *diff_args], check=False)
    for entry in parse_name_status_z(ns_proc.stdout):
        records_by_path[entry.path] = FileDiffRecord(
            path=entry.path, old_path=entry.old_path, status=entry.status
        )

    num_proc = _run_git(repo_root, ["diff", "--numstat", "-z", "-M", *diff_args], check=False)
    for path, (added, removed) in parse_numstat_z(num_proc.stdout).items():
        if path in records_by_path:
            records_by_path[path].lines_added = added
            records_by_path[path].lines_removed = removed

    # Capture compact unified patch excerpts per file. quotePath=off keeps non-ASCII names
    # verbatim in headers; anything still quoted is decoded by the parser.
    patch_proc = _run_git(
        repo_root,
        [
            "-c",
            "core.quotePath=off",
            "diff",
            "--no-color",
            "--no-ext-diff",
            "-U2",
            "-M",
            *diff_args,
        ],
        check=False,
    )
    for file_path, excerpt in split_unified_patch_by_file(patch_proc.stdout).items():
        if file_path in records_by_path:
            records_by_path[file_path].patch_excerpt = excerpt[:MAX_PATCH_EXCERPT_CHARS]

    # When comparing against live working tree, also include untracked source files!
    if is_working_tree:
        untracked_proc = _run_git(
            repo_root,
            ["ls-files", "-z", "--others", "--exclude-standard"],
            check=False,
        )
        for u_posix in untracked_proc.stdout.split("\0"):
            if not u_posix or u_posix in records_by_path or _is_generated_doc_or_artifact(u_posix):
                continue
            full_path = repo_root / Path(u_posix)
            if full_path.is_file() and _should_materialize_path(u_posix):
                try:
                    text = full_path.read_text(encoding="utf-8", errors="replace")
                    loc = len(text.splitlines())
                    preview = "\n".join(f"+{ln}" for ln in text.splitlines()[:35])
                except OSError:
                    loc = 0
                    preview = ""
                records_by_path[u_posix] = FileDiffRecord(
                    path=u_posix,
                    status=ChangeStatus.ADDED,
                    lines_added=loc,
                    lines_removed=0,
                    patch_excerpt=preview[:MAX_PATCH_EXCERPT_CHARS],
                )

    return [
        records_by_path[k] for k in sorted(records_by_path) if not _is_generated_doc_or_artifact(k)
    ]
