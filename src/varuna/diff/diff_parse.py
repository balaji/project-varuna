"""Pure parsers for `git diff` output. No I/O: every function takes git's stdout as a string.

Path-listing commands are run with `-z`, so paths arrive verbatim (no C-style quoting of
non-ASCII names, no ambiguity with tabs or ` => `). Unified patches cannot use `-z`; their
header paths are unquoted with `unquote_git_path`.
"""

from __future__ import annotations

from dataclasses import dataclass

from varuna.models.diff_schema import ChangeStatus

DEV_NULL = "/dev/null"

_C_ESCAPES = {
    "a": 0x07,
    "b": 0x08,
    "t": 0x09,
    "n": 0x0A,
    "v": 0x0B,
    "f": 0x0C,
    "r": 0x0D,
    '"': 0x22,
    "\\": 0x5C,
}


@dataclass(frozen=True)
class NameStatusEntry:
    status: ChangeStatus
    path: str
    old_path: str | None = None


def unquote_git_path(raw: str) -> str:
    """Decode a path as git prints it in patch headers (C-quoted when it has special bytes)."""
    if len(raw) < 2 or not (raw.startswith('"') and raw.endswith('"')):
        return raw
    body = raw[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        ch = body[i]
        if ch != "\\" or i + 1 >= len(body):
            out.extend(ch.encode("utf-8"))
            i += 1
            continue
        nxt = body[i + 1]
        if nxt in "01234567" and i + 4 <= len(body):
            octal = body[i + 1 : i + 4]
            out.append(int(octal, 8) & 0xFF)
            i += 4
        elif nxt in _C_ESCAPES:
            out.append(_C_ESCAPES[nxt])
            i += 2
        else:
            out.extend(("\\" + nxt).encode("utf-8"))
            i += 2
    return out.decode("utf-8", errors="replace")


def _status_from_code(code: str) -> ChangeStatus:
    if code.startswith("A"):
        return ChangeStatus.ADDED
    if code.startswith("D"):
        return ChangeStatus.REMOVED
    return ChangeStatus.MODIFIED


def parse_name_status_z(output: str) -> list[NameStatusEntry]:
    """Parse `git diff --name-status -z -M`: `CODE\\0path\\0`, or `RNNN\\0old\\0new\\0` / `CNNN...`."""
    tokens = output.split("\0")
    entries: list[NameStatusEntry] = []
    i = 0
    while i < len(tokens):
        code = tokens[i].strip()
        if not code:
            i += 1
            continue
        if code[0] in "RC" and i + 2 < len(tokens):
            old_p, new_p = tokens[i + 1], tokens[i + 2]
            if code[0] == "R":
                entries.append(NameStatusEntry(ChangeStatus.MODIFIED, new_p, old_p))
            else:  # copy: the new path is an addition
                entries.append(NameStatusEntry(ChangeStatus.ADDED, new_p))
            i += 3
        elif i + 1 < len(tokens):
            entries.append(NameStatusEntry(_status_from_code(code), tokens[i + 1]))
            i += 2
        else:
            break
    return entries


def parse_numstat_z(output: str) -> dict[str, tuple[int, int]]:
    """Parse `git diff --numstat -z -M` into `{new_path: (added, removed)}`.

    Normal entry: `A\\tR\\tpath\\0`. Rename/copy: `A\\tR\\t\\0old\\0new\\0`. Binary files
    report `-` counts, which become 0.
    """
    tokens = output.split("\0")
    stats: dict[str, tuple[int, int]] = {}
    i = 0
    while i < len(tokens):
        head = tokens[i]
        i += 1
        if not head.strip():
            continue
        parts = head.split("\t", 2)
        if len(parts) < 3:
            continue
        added = int(parts[0]) if parts[0].isdigit() else 0
        removed = int(parts[1]) if parts[1].isdigit() else 0
        if parts[2]:
            path = parts[2]
        else:
            if i + 1 >= len(tokens):
                break
            path = tokens[i + 1]  # tokens[i] is the old path
            i += 2
        stats[path] = (added, removed)
    return stats


def _header_path(line: str, prefix: str) -> str | None:
    raw = unquote_git_path(line[4:].rstrip("\n").split("\t", 1)[0])
    if raw == DEV_NULL:
        return None
    return raw[len(prefix) :] if raw.startswith(prefix) else raw


def split_unified_patch_by_file(patch_text: str) -> dict[str, str]:
    """Split a unified diff into `{path: hunk lines}`.

    `diff --git` is the only file boundary. `---`/`+++` are read as headers only before the
    first hunk, so an added line whose text starts with `++ ` cannot switch files. A deletion
    (`+++ /dev/null`) is keyed by its old path.
    """
    excerpts: dict[str, list[str]] = {}
    current: list[str] | None = None
    in_header = False
    old_path: str | None = None
    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            current, in_header, old_path = None, True, None
            continue
        if in_header:
            if line.startswith("--- "):
                old_path = _header_path(line, "a/")
            elif line.startswith("+++ "):
                path = _header_path(line, "b/") or old_path
                if path is not None:
                    current = excerpts.setdefault(path, [])
            elif line.startswith("@@"):
                in_header = False
                if current is None and old_path is not None:
                    current = excerpts.setdefault(old_path, [])
                if current is not None:
                    current.append(line)
            continue
        if current is not None and line[:1] in ("@", "+", "-"):
            current.append(line)
    return {k: "\n".join(v) for k, v in excerpts.items()}
