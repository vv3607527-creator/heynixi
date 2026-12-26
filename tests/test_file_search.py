from __future__ import annotations

import os
from pathlib import Path

from localvoice.file_search import search_files


def _touch(path: Path, text: str = "data") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_search_matches_names_and_ranks(tmp_path: Path) -> None:
    _touch(tmp_path / "invoice.pdf")
    _touch(tmp_path / "my-invoice-draft.txt")
    _touch(tmp_path / "other.txt")

    result = search_files([str(tmp_path)], "invoice")
    assert [hit.name for hit in result.hits] == ["invoice.pdf", "my-invoice-draft.txt"]
    assert result.truncated is False
    assert result.errors == []


def test_search_is_confined_to_roots(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    outside = tmp_path / "outside"
    _touch(root / "inside.txt")
    _touch(outside / "outside-secret.txt")

    result = search_files([str(root)], "secret")
    assert result.hits == []
    result = search_files([str(root)], "inside")
    assert [hit.name for hit in result.hits] == ["inside.txt"]


def test_search_skips_hidden_and_common_dirs(tmp_path: Path) -> None:
    _touch(tmp_path / ".hidden" / "invoice-secret.txt")
    _touch(tmp_path / "node_modules" / "invoice-dep.txt")
    _touch(tmp_path / "visible-invoice.txt")

    result = search_files([str(tmp_path)], "invoice")
    assert [hit.name for hit in result.hits] == ["visible-invoice.txt"]


def test_search_does_not_follow_symlinks(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    _touch(outside / "invoice-escape.txt")
    root.mkdir()
    if not hasattr(os, "symlink"):
        return
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        return

    result = search_files([str(root)], "invoice")
    assert result.hits == []


def test_search_depth_and_result_limits(tmp_path: Path) -> None:
    _touch(tmp_path / "one" / "two" / "deep-invoice.txt")
    _touch(tmp_path / "shallow-invoice.txt")

    shallow = search_files([str(tmp_path)], "invoice", max_depth=1)
    assert [hit.name for hit in shallow.hits] == ["shallow-invoice.txt"]

    deep = search_files([str(tmp_path)], "invoice", max_depth=5)
    assert {hit.name for hit in deep.hits} == {"shallow-invoice.txt", "deep-invoice.txt"}

    limited = search_files([str(tmp_path)], "invoice", max_results=1)
    assert len(limited.hits) == 1
    assert limited.truncated is True


def test_search_entry_cap_and_empty_states(tmp_path: Path) -> None:
    for index in range(30):
        _touch(tmp_path / f"file-{index}.txt")
    capped = search_files([str(tmp_path)], "file", max_entries=5, max_results=50)
    assert capped.truncated is True
    assert capped.scanned == 6

    assert search_files([], "x").errors
    assert search_files([str(tmp_path)], "   ").errors
    missing = search_files([str(tmp_path / "missing")], "x")
    assert missing.errors


def test_search_tokens_are_anded(tmp_path: Path) -> None:
    _touch(tmp_path / "quarterly-report-2026.pdf")
    _touch(tmp_path / "report.txt")
    result = search_files([str(tmp_path)], "quarterly report")
    assert [hit.name for hit in result.hits] == ["quarterly-report-2026.pdf"]
