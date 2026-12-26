"""Bounded, read-only filename search inside user-approved folders.

Search never executes a shell, never follows symlinks, and never leaves the
configured roots. File contents are not read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "$recycle.bin",
    "system volume information",
    "lost+found",
}


@dataclass(frozen=True)
class FileHit:
    path: str
    name: str
    size: int
    modified_at: float


@dataclass(frozen=True)
class SearchResult:
    query: str
    roots: list[str]
    hits: list[FileHit] = field(default_factory=list)
    scanned: int = 0
    truncated: bool = False
    errors: list[str] = field(default_factory=list)


def normalized_roots(roots: list[str] | tuple[str, ...]) -> list[Path]:
    seen: set[Path] = set()
    result: list[Path] = []
    for item in roots:
        if not item or not item.strip():
            continue
        try:
            path = Path(item).expanduser().resolve()
        except OSError:
            continue
        if path not in seen:
            seen.add(path)
            result.append(path)
    return result


def search_files(
    roots: list[str] | tuple[str, ...],
    query: str,
    *,
    max_results: int = 25,
    max_depth: int = 6,
    max_entries: int = 50_000,
) -> SearchResult:
    clean_query = (query or "").strip().strip('"').strip("'")
    tokens = [token for token in _tokenize(clean_query) if token]
    resolved_roots = normalized_roots(list(roots))
    errors: list[str] = []

    if not clean_query:
        return SearchResult(
            query="", roots=[str(path) for path in resolved_roots], errors=["Enter a file name to find."]
        )
    if not resolved_roots:
        return SearchResult(
            query=clean_query,
            roots=[],
            errors=["No search folders are configured. Add folders in Settings."],
        )

    candidates: list[tuple[int, str, FileHit]] = []
    scanned = 0
    hit_cap = False
    entry_cap = False
    limit = max(1, int(max_results))
    depth_limit = max(1, int(max_depth))

    for root in resolved_roots:
        if not root.exists() or not root.is_dir():
            errors.append(f"Search folder is unavailable: {root}")
            continue
        stack: list[tuple[Path, int]] = [(root, 0)]
        while stack:
            directory, depth = stack.pop()
            if depth > depth_limit:
                continue
            try:
                entries = list(os.scandir(directory))
            except OSError as exc:
                errors.append(f"Could not read {directory}: {exc.strerror or exc}")
                continue

            for entry in entries:
                scanned += 1
                if scanned > max_entries:
                    entry_cap = True
                    break
                if entry.name.startswith("."):
                    continue
                try:
                    is_symlink = entry.is_symlink()
                    if is_symlink:
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.casefold() in SKIP_DIRS:
                            continue
                        if depth < depth_limit:
                            stack.append((Path(entry.path), depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    hit = _match(entry, tokens)
                    if hit is None:
                        continue
                    candidates.append((_rank(clean_query, hit.name), hit.name.casefold(), hit))
                    if len(candidates) > limit:
                        hit_cap = True
                except OSError:
                    continue

            if entry_cap:
                break
        if entry_cap:
            break

    candidates.sort(key=lambda item: (item[0], item[1], item[2].path))
    hits = [item[2] for item in candidates[:limit]]
    return SearchResult(
        query=clean_query,
        roots=[str(path) for path in resolved_roots],
        hits=hits,
        scanned=scanned,
        truncated=hit_cap or entry_cap,
        errors=errors,
    )


def _tokenize(query: str) -> list[str]:
    return [token.casefold() for token in query.replace("_", " ").split() if token]


def _match(entry: os.DirEntry[str], tokens: list[str]) -> FileHit | None:
    folded = entry.name.casefold()
    if not all(token in folded for token in tokens):
        return None
    try:
        stat = entry.stat(follow_symlinks=False)
    except OSError:
        return None
    return FileHit(
        path=str(Path(entry.path).resolve()),
        name=entry.name,
        size=int(stat.st_size),
        modified_at=float(stat.st_mtime),
    )


def _rank(query: str, name: str) -> int:
    folded_name = name.casefold()
    folded_query = query.casefold()
    if folded_name == folded_query:
        return 0
    if folded_name.startswith(folded_query):
        return 1
    if folded_query in folded_name:
        return 2
    return 3
