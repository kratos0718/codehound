"""Command-line interface: ``codehound scan <path>``."""

from __future__ import annotations

import argparse
import inspect
import json
import os
import sys

from codehound import __version__
from codehound.baseline import new_findings, write_baseline
from codehound.checks import ALL_CHECKS, get_checks
from codehound.config import load_config
from codehound.core import (
    DEFAULT_SKIP_DIRS,
    UNSCANNABLE,
    build_parents,
    iter_python_files,
    read_and_parse,
    scan_files,
)
from codehound.fixes import fix_source
from codehound.sarif import to_sarif
from codehound.terminal import format_findings_text, format_summary


def _apply_fixes(paths: list[str], skip_dirs: frozenset, codes: set[str]) -> tuple[int, int]:
    """Rewrite every fixable finding of ``codes`` in place. Returns ``(files_changed, edit_count)``."""
    files_changed = 0
    total_edits = 0
    for root in paths:
        for path in iter_python_files(root, skip_dirs):
            try:
                source, encoding, tree = read_and_parse(path)
            except UNSCANNABLE:
                continue  # the scan that follows reports these
            new_source, count = fix_source(source, tree, build_parents(tree), codes)
            if count:
                with open(path, "wb") as fh:
                    fh.write(new_source.encode(encoding))
                files_changed += 1
                total_edits += count
    return files_changed, total_edits


def _cmd_scan(args: argparse.Namespace) -> int:
    config = load_config()

    select_arg = args.select or (",".join(config.select) if config.select else None)
    selected = [s.strip() for s in select_arg.split(",")] if select_arg else None
    checks = get_checks(selected)
    if not checks:
        print(f"No checks matched: {select_arg}", file=sys.stderr)
        return 2

    paths = args.paths or config.paths or ["."]
    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        # Reporting "0 issues" for a mistyped path would keep a CI job green forever.
        print(f"No such file or directory: {', '.join(missing)}", file=sys.stderr)
        return 2

    skip = set(DEFAULT_SKIP_DIRS)
    if args.include_tests:
        skip -= {"tests", "test", "testing"}
    skip |= set(config.exclude)
    if args.exclude:
        skip |= {e.strip() for e in args.exclude.split(",") if e.strip()}

    if args.fix:
        files_changed, edit_count = _apply_fixes(
            paths, frozenset(skip), {c.code for c in checks}
        )
        if edit_count:
            print(f"Fixed {edit_count} issue(s) in {files_changed} file(s).", file=sys.stderr)

    all_files: list[str] = []
    for path in paths:
        all_files.extend(iter_python_files(path, frozenset(skip)))
    skipped: list[tuple[str, str]] = []
    findings = scan_files(all_files, checks, skipped=skipped)

    if args.write_baseline:
        try:
            write_baseline(args.write_baseline, findings)
        except OSError as exc:
            print(f"Can't write baseline: {exc}", file=sys.stderr)
            return 2
        print(f"Recorded {len(findings)} issue(s) in {args.write_baseline}.", file=sys.stderr)
        findings = []
    elif args.baseline:
        try:
            fresh = new_findings(args.baseline, findings)
        except (OSError, ValueError) as exc:
            print(f"Can't use baseline {args.baseline}: {exc}", file=sys.stderr)
            return 2
        print(f"Hid {len(findings) - len(fresh)} issue(s) in the baseline.", file=sys.stderr)
        findings = fresh

    if args.format == "json":
        print(json.dumps([f.as_dict() for f in findings], indent=2))
    elif args.format == "csv":
        print("path,line,col,code,message")
        for f in findings:
            msg = f.message.replace('"', "'")
            print(f'{f.path},{f.line},{f.col},{f.code},"{msg}"')
    elif args.format == "sarif":
        print(json.dumps(to_sarif(findings, ALL_CHECKS), indent=2))
    else:  # text
        for line in format_findings_text(findings):
            print(line)
        print(f"\n{format_summary(findings)}", file=sys.stderr)

    if skipped:
        print(f"Skipped {len(skipped)} file(s) that could not be parsed:", file=sys.stderr)
        for path, reason in skipped:
            print(f"  {path}: {reason}", file=sys.stderr)

    if findings and not args.exit_zero:
        return 1
    return 0


def _cmd_list(_args: argparse.Namespace) -> int:
    for cls in ALL_CHECKS:
        print(f"{cls.code}  {cls.name}\n      {cls.description}")
    return 0


def _cmd_explain(args: argparse.Namespace) -> int:
    wanted = args.check.lower()
    for cls in ALL_CHECKS:
        if wanted in (cls.code.lower(), cls.name):
            text = inspect.getdoc(sys.modules[cls.__module__]).removeprefix(f"{cls.code} - ")
            print(f"{cls.code}  {cls.name}\n\n{text}")
            return 0
    print(f"Unknown check: {args.check} (see `codehound list`)", file=sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codehound",
        description="AST-based static analyzer that hunts real bugs in Python code.",
    )
    parser.add_argument("--version", action="version", version=f"codehound {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="scan one or more files/directories for issues")
    scan.add_argument(
        "paths",
        nargs="*",
        metavar="path",
        help=(
            "file(s) or director(y/ies) to scan (accepts multiple, for pre-commit). "
            "Defaults to `paths` in pyproject.toml's [tool.codehound], then `.`"
        ),
    )
    scan.add_argument(
        "--select",
        help=(
            "comma-separated check codes/names to run (default: `select` in "
            "pyproject.toml's [tool.codehound], else all), e.g. CH001,CH006"
        ),
    )
    scan.add_argument(
        "--exclude",
        help=(
            "comma-separated extra directory names to skip, merged with the "
            "built-in defaults and pyproject.toml's [tool.codehound] `exclude`"
        ),
    )
    scan.add_argument(
        "--format",
        choices=["text", "json", "csv", "sarif"],
        default="text",
        help="output format (default: text; sarif for GitHub Code Scanning)",
    )
    scan.add_argument(
        "--include-tests",
        action="store_true",
        help="also scan tests/ directories (skipped by default)",
    )
    scan.add_argument(
        "--exit-zero",
        action="store_true",
        help="always exit 0, even when issues are found",
    )
    scan.add_argument(
        "--fix",
        action="store_true",
        help=(
            "rewrite fixable findings in place before reporting (currently CH017, "
            "and CH004 only inside async functions - see docs/ARCHITECTURE.md)"
        ),
    )
    baseline = scan.add_mutually_exclusive_group()
    baseline.add_argument(
        "--baseline",
        metavar="FILE",
        help="only report issues that aren't recorded in FILE",
    )
    baseline.add_argument(
        "--write-baseline",
        metavar="FILE",
        help="record the current issues in FILE and exit 0",
    )
    scan.set_defaults(func=_cmd_scan)

    listp = sub.add_parser("list", help="list available checks")
    listp.set_defaults(func=_cmd_list)

    explain = sub.add_parser("explain", help="explain what a check looks for and why")
    explain.add_argument("check", help="a check's code or name, e.g. CH001")
    explain.set_defaults(func=_cmd_explain)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
