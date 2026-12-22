"""Autofix support for a small set of checks where the rewrite is
mechanical and unambiguous.

Deliberately narrow, on purpose: only CH017 and CH004 ship a `--fix`.

- **CH017** (`collections.<ABC>` -> `collections.abc.<ABC>`) is a pure
  rename - the ABC exists at the new location under the exact same name.
  An import that also pulls in something else (`from collections import
  Mapping, deque`) is left alone: `deque` isn't in `collections.abc`, so
  rewriting the module name would break the import. The attribute form
  relies on something having imported `collections.abc`, which on Python
  3.12 and older `import collections` alone doesn't do.
- **CH004** (`asyncio.get_event_loop()` -> `asyncio.get_running_loop()`)
  is only a safe rewrite *inside* an `async def` - outside one,
  `get_running_loop()` raises `RuntimeError` where `get_event_loop()`
  wouldn't (it creates/returns a loop instead), so those calls are left
  as detection-only and not touched by `--fix`.

Every other check either needs judgment calls this tool isn't in a
position to make automatically (is this "leak" actually intentional?)
or an import that may or may not already be in scope (CH003's
`datetime.now(timezone.utc)` needs `timezone` imported, and guessing
wrong there - silently injecting an import, or leaving a `NameError` -
is worse than just reporting the finding and letting a human fix it).

Edits are computed from the same AST position info the checks
themselves use (`lineno`/`col_offset`/`end_lineno`/`end_col_offset`),
converted to absolute offsets and applied in one pass, in reverse order
so an earlier edit's offsets are never invalidated by a later one
changing the length ahead of it. All of that happens on the UTF-8 bytes,
because that is what `ast` counts columns in, and because `bytes` splits
lines only where Python does (`str` also splits on form feeds).
"""

from __future__ import annotations

import ast
from typing import Collection

from codehound.core import _is_line_suppressed, _parse_noqa_lines, enclosing_function

FIXABLE_CODES = {"CH004", "CH017"}

_ABC_NAMES = {
    "Mapping",
    "MutableMapping",
    "Sequence",
    "MutableSequence",
    "Iterable",
    "Iterator",
    "Callable",
    "Hashable",
    "Sized",
    "Container",
    "Set",
    "MutableSet",
    "ByteString",
    "Coroutine",
    "Awaitable",
    "AsyncIterable",
    "AsyncIterator",
    "Reversible",
    "Collection",
    "Generator",
    "KeysView",
    "ItemsView",
    "ValuesView",
}

# (start_line, start_col, end_line, end_col, check_code)
Edit = tuple[int, int, int, int, str]


def _line_offsets(source: bytes) -> list[int]:
    """Absolute byte offset where each 1-indexed line starts."""
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _to_offset(line_offsets: list[int], line: int, col: int) -> int:
    return line_offsets[line - 1] + col


def _collect_edits(tree: ast.AST, parents: dict) -> list[Edit]:
    edits: list[Edit] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if (
                node.module == "collections"
                and node.level == 0
                and all(alias.name in _ABC_NAMES for alias in node.names)
            ):
                edits.append(
                    (node.lineno, node.col_offset, node.end_lineno, node.end_col_offset, "CH017")
                )
        elif (
            isinstance(node, ast.Attribute)
            and node.attr in _ABC_NAMES
            and isinstance(node.value, ast.Name)
            and node.value.id == "collections"
        ):
            edits.append(
                (node.lineno, node.col_offset, node.end_lineno, node.end_col_offset, "CH017")
            )
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get_event_loop"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "asyncio"
        ):
            fn = enclosing_function(node, parents)
            if isinstance(fn, ast.AsyncFunctionDef):
                func = node.func
                edits.append(
                    (func.lineno, func.col_offset, func.end_lineno, func.end_col_offset, "CH004")
                )
    return edits


def _apply_span_rewrite(text: bytes, code: str) -> bytes:
    if code == "CH004":
        return text.replace(b"get_event_loop", b"get_running_loop", 1)
    # CH017: the span is exactly `from collections import ...` or
    # `collections.<ABC>` - "collections" appears exactly once in either.
    return text.replace(b"collections", b"collections.abc", 1)


def fix_source(
    source: str,
    tree: ast.AST,
    parents: dict,
    codes: Collection[str] = FIXABLE_CODES,
) -> tuple[str, int]:
    """Return ``(new_source, edit_count)``. ``new_source is source`` (no
    copy) when there's nothing to fix.

    Only rewrites checks in ``codes``, and never a line whose ``# noqa``
    suppresses that check."""
    noqa_lines = _parse_noqa_lines(source)
    edits = [
        edit
        for edit in _collect_edits(tree, parents)
        if edit[4] in codes and not _is_line_suppressed(edit[0], edit[4], noqa_lines)
    ]
    if not edits:
        return source, 0

    result = source.encode("utf-8")
    line_offsets = _line_offsets(result)
    spans = [
        (_to_offset(line_offsets, sl, sc), _to_offset(line_offsets, el, ec), code)
        for sl, sc, el, ec, code in edits
    ]
    spans.sort(reverse=True)

    count = 0
    for start, end, code in spans:
        old = result[start:end]
        new = _apply_span_rewrite(old, code)
        # Before Python 3.12, positions inside an f-string can be wrong, and
        # then the span doesn't contain the name to replace.
        if new != old:
            result = result[:start] + new + result[end:]
            count += 1
    return (result.decode("utf-8"), count) if count else (source, 0)
