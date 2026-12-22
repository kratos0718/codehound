# Changelog

## 1.18.0

### Added

- **CH001 follows synchronous SDK clients.** `client.chat.completions.create()` in an `async def` is flagged when the file shows that `client` is synchronous. Covers `openai`, `anthropic`, `groq`, `together`, `cohere`, `huggingface_hub`, `ollama`, `tavily`, `httpx`, `httpx2` and `requests.Session`. Names imported directly (`from time import sleep`) are recognized too.
- `codehound scan --write-baseline FILE` and `--baseline FILE`, to adopt codehound on an existing project and only hear about new issues.
- `codehound explain CH001` prints what a check looks for and why.
- Four checks: CH101 to CH104.

### Changed

- Scanning takes about a fifth of the CPU time it did in 1.16.0 (400 litellm files on Python 3.12: 14.9s to 2.6s). The syntax tree is walked once per file instead of once per check.
- A path that doesn't exist exits with 2. It used to report 0 issues.
- Files that can't be read or parsed are listed on stderr. They used to count as clean, or crash the run.
- The GitHub Action scans with Python 3.14, so it can parse newer syntax.

### Fixed

- `--fix` ignored `--select` and `# noqa`.
- `--fix` broke `from collections import Mapping, deque`, because `deque` isn't in `collections.abc`.
- `--fix` missed code after non-ASCII text on the same line, and changed the file's line endings.
- Files with a BOM or a coding cookie were skipped.
- A form feed shifted the line a `# noqa` applied to.
- SyntaxWarnings from the scanned code were printed, and under `-W error` hid the whole file.
- False positives:
  - CH001 and CH008 on a call inside a lambda, such as `run_in_executor(None, lambda: requests.get(url))`
  - CH017 on a project's own `.collections` module
  - CH005, CH007, CH014, CH052, CH062, CH075, CH081, CH085, CH090 and CH091, described in [`docs/HISTORY.md`](docs/HISTORY.md)

## 1.16.0 and earlier

See the [GitHub releases](https://github.com/kratos0718/codehound/releases).
