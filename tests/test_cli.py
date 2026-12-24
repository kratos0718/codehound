"""End-to-end tests for `codehound scan`: what it does with files it can't
scan, and what `--fix` leaves on disk."""

from __future__ import annotations

import json
import warnings

import pytest

from codehound.checks import ALL_CHECKS, get_checks
from codehound.cli import main
from codehound.core import _MIN_FILES_FOR_PARALLEL, scan_file, scan_files

BUG = "def f(x=[]):\n    x.append(1)\n    return x\n"


def _codes(path) -> list[str]:
    return [f.code for f in scan_file(str(path), get_checks(["CH002"]))]


@pytest.mark.parametrize(
    "data",
    [
        b"\xef\xbb\xbf" + BUG.encode(),
        b"# -*- coding: latin-1 -*-\n# caf\xe9\n" + BUG.encode(),
        BUG.replace("\n", "\r\n").encode(),
    ],
    ids=["bom", "latin-1", "crlf"],
)
def test_scans_every_valid_source_encoding(tmp_path, data):
    path = tmp_path / "mod.py"
    path.write_bytes(data)
    assert _codes(path) == ["CH002"]


def test_syntax_warnings_in_scanned_code_do_not_hide_the_file(tmp_path):
    path = tmp_path / "mod.py"
    path.write_text('P = "\\d+"\n' + BUG)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _codes(path) == ["CH002"]


@pytest.mark.parametrize(
    "data",
    [b"def broken(:\n", b"x = 1\n\0\n", b"# caf\xe9\n", b"# coding: no-such-codec\n", b"# coding: rot13\n"],
    ids=["syntax-error", "null-byte", "not-utf-8", "unknown-codec", "non-text-codec"],
)
def test_unscannable_file_is_reported_not_silently_clean(tmp_path, capsys, data):
    (tmp_path / "bad.py").write_bytes(data)
    (tmp_path / "good.py").write_text(BUG)

    assert main(["scan", str(tmp_path), "--select", "CH002", "--format", "json"]) == 1

    out, err = capsys.readouterr()
    assert [f["code"] for f in json.loads(out)] == ["CH002"]
    assert "Skipped 1 file(s)" in err
    assert "bad.py" in err


def test_skipped_files_are_collected_from_the_process_pool(tmp_path):
    paths = []
    for i in range(_MIN_FILES_FOR_PARALLEL + 4):
        path = tmp_path / f"mod_{i}.py"
        path.write_text("def broken(:\n" if i % 5 == 0 else BUG)
        paths.append(str(path))

    skipped: list[tuple[str, str]] = []
    findings = scan_files(paths, get_checks(["CH002"]), workers=2, skipped=skipped)

    assert [p for p, _ in skipped] == paths[::5]
    assert all(reason.startswith("SyntaxError") for _, reason in skipped)
    assert len(findings) == len(paths) - len(skipped)


def test_missing_path_is_an_error(tmp_path, capsys):
    assert main(["scan", str(tmp_path / "typo"), "--exit-zero"]) == 2
    assert "No such file or directory" in capsys.readouterr().err


LOOP = "import asyncio\n{}async def f():\n    return asyncio.get_event_loop()\n"


@pytest.mark.parametrize(
    "before",
    [
        LOOP.format("").replace("\n", "\r\n").encode(),
        b"\xef\xbb\xbf" + LOOP.format("").encode(),
        b"# coding: latin-1\n# caf\xe9\n" + LOOP.format("").encode(),
        LOOP.format("\f\n").encode(),
        'import asyncio\nasync def f():\n    s = "नमस्ते"; return asyncio.get_event_loop()\n'.encode(),
    ],
    ids=["crlf", "bom", "latin-1", "form-feed", "multi-byte"],
)
def test_fix_changes_only_the_fixed_name(tmp_path, before):
    path = tmp_path / "mod.py"
    path.write_bytes(before)
    after = before.replace(b"get_event_loop", b"get_running_loop")

    main(["scan", str(path), "--fix"])
    assert path.read_bytes() == after

    main(["scan", str(path), "--fix"])
    assert path.read_bytes() == after


def test_fix_only_touches_selected_checks(tmp_path):
    path = tmp_path / "mod.py"
    path.write_text("from collections import Mapping\n")
    main(["scan", str(path), "--fix", "--select", "CH004"])
    assert path.read_text() == "from collections import Mapping\n"
    main(["scan", str(path), "--fix", "--select", "CH017"])
    assert path.read_text() == "from collections.abc import Mapping\n"


def _scan(*args) -> int:
    return main(["scan", *map(str, args), "--select", "CH002", "--format", "json"])


def test_baseline_hides_known_findings_and_reports_new_ones(tmp_path, capsys):
    mod, base = tmp_path / "mod.py", tmp_path / "baseline.json"
    mod.write_text(BUG)
    assert _scan(tmp_path, "--write-baseline", base) == 0
    assert _scan(tmp_path, "--baseline", base) == 0

    # Shifting the line doesn't bring it back.
    mod.write_text("import os\n\n\n" + BUG)
    assert _scan(tmp_path, "--baseline", base) == 0

    # A second, identical bug is new.
    mod.write_text(BUG + BUG)
    capsys.readouterr()
    assert _scan(tmp_path, "--baseline", base) == 1
    assert len(json.loads(capsys.readouterr().out)) == 1

    # So is the same line in another file.
    mod.write_text(BUG)
    (tmp_path / "other.py").write_text(BUG)
    assert _scan(tmp_path, "--baseline", base) == 1


def test_baseline_works_from_another_directory(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    (src / "mod.py").write_text(BUG)
    monkeypatch.chdir(tmp_path)
    assert _scan("src", "--write-baseline", "baseline.json") == 0
    assert '"path": "src/mod.py"' in (tmp_path / "baseline.json").read_text()
    monkeypatch.chdir(src)
    assert _scan(".", "--baseline", "../baseline.json") == 0


@pytest.mark.parametrize("content", [None, "not json", "[]", '{"version": 99, "findings": []}'])
def test_unusable_baseline_is_an_error(tmp_path, capsys, content):
    base = tmp_path / "baseline.json"
    if content is not None:
        base.write_text(content)
    (tmp_path / "mod.py").write_text("x = 1\n")
    assert _scan(tmp_path, "--baseline", base) == 2
    assert "Can't use baseline" in capsys.readouterr().err


@pytest.mark.parametrize("cls", ALL_CHECKS, ids=lambda cls: cls.code)
def test_every_check_can_be_explained(cls, capsys):
    assert main(["explain", cls.code.lower()]) == 0
    out = capsys.readouterr().out
    assert cls.name in out
    assert len(out) > 200


def test_explain_accepts_a_name_and_rejects_unknown_checks(capsys):
    assert main(["explain", "blocking-call-in-async"]) == 0
    assert main(["explain", "CH999"]) == 2
