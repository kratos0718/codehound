"""Baselines: adopt codehound on an existing project without fixing it first.

``--write-baseline FILE`` records today's findings, and ``--baseline FILE``
then reports only what isn't in the record.

A finding is identified by its file, check and source line text. Line numbers
aren't part of it, because they shift with every edit above. Identical lines
are counted, so adding a second copy of a recorded bug is still reported.
"""

from __future__ import annotations

import json
import os
from collections import Counter

from codehound.core import Finding, read_and_parse, split_lines

_VERSION = 1


def _keys(findings: list[Finding], root: str) -> list[tuple[str, str, str]]:
    lines: dict[str, list[str]] = {}
    keys = []
    for f in findings:
        if f.path not in lines:
            lines[f.path] = split_lines(read_and_parse(f.path)[0])
        path = os.path.relpath(os.path.abspath(f.path), root).replace(os.sep, "/")
        keys.append((path, f.code, lines[f.path][f.line - 1].strip()))
    return keys


def _root(baseline_path: str) -> str:
    # Relative to the baseline file, so it works from any directory.
    return os.path.dirname(os.path.abspath(baseline_path))


def write_baseline(baseline_path: str, findings: list[Finding]) -> None:
    counts = Counter(_keys(findings, _root(baseline_path)))
    entries = [
        {"path": path, "code": code, "line": line, "count": count}
        for (path, code, line), count in sorted(counts.items())
    ]
    with open(baseline_path, "w", encoding="utf-8") as fh:
        json.dump({"version": _VERSION, "findings": entries}, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def new_findings(baseline_path: str, findings: list[Finding]) -> list[Finding]:
    """The findings not covered by the baseline. Raises ``OSError`` or
    ``ValueError`` if the baseline can't be used."""
    with open(baseline_path, encoding="utf-8") as fh:
        data = json.load(fh)
    try:
        if data["version"] != _VERSION:
            raise ValueError(f"unsupported version {data['version']!r}")
        known = Counter({(e["path"], e["code"], e["line"]): e["count"] for e in data["findings"]})
    except (KeyError, TypeError) as exc:
        raise ValueError("not a codehound baseline") from exc

    fresh = []
    for finding, key in zip(findings, _keys(findings, _root(baseline_path))):
        if known[key] > 0:
            known[key] -= 1
        else:
            fresh.append(finding)
    return fresh
