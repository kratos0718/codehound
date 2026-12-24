<p align="center">
  <img src="https://raw.githubusercontent.com/kratos0718/codehound/main/assets/logo.png" alt="codehound" width="180">
</p>

<h1 align="center">codehound</h1>

<p align="center">Finds the Python bugs that pass code review and fail in production:<br>blocked event loops, lost tasks, leaked files and shared state.</p>

<p align="center">
  <a href="https://github.com/kratos0718/codehound/actions/workflows/ci.yml"><img src="https://github.com/kratos0718/codehound/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/codehound/"><img src="https://img.shields.io/pypi/v/codehound.svg" alt="PyPI"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-blue" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license">
  <a href="https://doi.org/10.5281/zenodo.24367554"><img src="https://img.shields.io/badge/paper-10.5281%2Fzenodo.24367554-blue" alt="Paper"></a>
</p>

```bash
pip install codehound
codehound scan src
```

Or [try it in your browser](https://kratos0718.github.io/codehound/). Nothing to install, and your code never leaves the page.

## What it catches

```python
from openai import OpenAI

client = OpenAI()

async def answer(question):
    return client.responses.create(model="...", input=question)
```

```
app.py:6:11: CH001 `openai.OpenAI().responses.create()` blocks the event loop inside async function `answer`; use `AsyncOpenAI`.
```

This works in every test and demo. In a server, each answer freezes all the other requests until the model has finished. The async version looks the same at the call, so `codehound` follows the client back to where it was created.

There are [104 checks](https://github.com/kratos0718/codehound/blob/main/docs/CHECKS.md), including:

- **Async:** blocking calls, tasks that can be garbage-collected before they finish, coroutines that never run
- **Leaks:** files, sockets, pools and subprocesses that are never closed, `lru_cache` keeping every `self` alive
- **Shared state:** mutable defaults, closures that all see the last loop value
- **Silent failures:** `finally` blocks that swallow exceptions, locks that stay locked after an error
- **Removed APIs:** standard-library names that no longer exist on newer Pythons

`codehound explain CH001` tells you what a check looks for and why it matters.

## Bugs it has found

The first checks came from bugs fixed by hand in AI frameworks. Pointing the tool at more projects then found others. These fixes were reviewed and merged by the maintainers:

| Project | Bug |
|---|---|
| [unsloth](https://github.com/unslothai/unsloth/pull/6135) | `time.sleep` blocking the event loop while loading a checkpoint |
| [agno](https://github.com/agno-agi/agno/pull/8186) | `requests.get` freezing a Discord bot on every attachment |
| [agno](https://github.com/agno-agi/agno/pull/8158) | `time.sleep` in an async vector store method |
| [agno](https://github.com/agno-agi/agno/pull/8161) | audio file never closed after transcription |
| [Xorbits Inference](https://github.com/xorbitsai/inference/pull/5055) | blocking call in an async model update |
| [Weaviate client](https://github.com/weaviate/weaviate-python-client/pull/2104) | `time.sleep` in the async wait for the server |
| [pydantic-ai](https://github.com/pydantic/pydantic-ai/pull/6189) | mutable default argument |
| [mem0](https://github.com/mem0ai/mem0/pull/5302) | mutable default arguments |
| [Black](https://github.com/psf/black/pull/5432) | file handles never closed |

Every check is run against real projects before it ships, and narrowed when it flags correct code. [`FINDINGS.md`](https://github.com/kratos0718/codehound/blob/main/docs/FINDINGS.md) lists what was found, including the false positives and the checks that were dropped. The [paper](https://doi.org/10.5281/zenodo.24367554) covers a study of 29 AI frameworks with the first six checks.

## Usage

```bash
codehound scan src tests/test_api.py     # files or directories
codehound scan src --select CH001,CH006  # only these checks
codehound scan src --exclude migrations  # skip more directories
codehound scan src --format sarif        # or json, csv
codehound scan src --fix                 # rewrite what's safe to rewrite
codehound list                           # every check
```

It exits with 1 if it finds something, 2 if it can't run (for example, a path that doesn't exist), and 0 otherwise. `--exit-zero` turns the 1 into a 0. Test, docs, example and vendored directories are skipped by default. A `.py` file that can't be parsed is listed as skipped, so run `codehound` on a Python at least as new as the code.

### On an existing project

Record what's there today, and only hear about new problems:

```bash
codehound scan src --write-baseline codehound-baseline.json
codehound scan src --baseline codehound-baseline.json
```

Commit the file. Recorded issues stay hidden when lines move around them, and come back if the line itself changes. `--fix` doesn't look at the baseline.

### Ignoring a finding

```python
time.sleep(1)  # noqa: CH001 - runs at startup, before the loop exists
```

### pre-commit

```yaml
repos:
  - repo: https://github.com/kratos0718/codehound
    rev: v1.18.0
    hooks:
      - id: codehound
```

### GitHub Action

```yaml
- uses: kratos0718/codehound@v1
  with:
    path: src
    # select: CH001,CH006        # default: all checks
    # fail-on-findings: "false"  # report without failing the build
    # upload-sarif: "false"      # skip the upload to Security > Code scanning
```

### Configuration

```toml
[tool.codehound]
select = ["CH001", "CH006"]
exclude = ["migrations"]
paths = ["src"]
```

This goes in `pyproject.toml` and needs Python 3.11 or newer to be read. Command-line options win over it.

### `--fix`

Only two rewrites are mechanical enough to automate:

- **CH017:** `collections.Mapping` to `collections.abc.Mapping`. An import that also names something else (`from collections import Mapping, deque`) is reported but not rewritten. On Python 3.12 and older, the attribute form needs something in the program to have imported `collections.abc` (`typing` does, for example).
- **CH004:** `asyncio.get_event_loop()` to `asyncio.get_running_loop()`, only where the code runs in an `async def`.

It respects `--select` and `# noqa`, and keeps the file's encoding and line endings.

## Should you use it?

Use [Ruff](https://docs.astral.sh/ruff/) first. It's faster, covers far more, and already has some of these checks. `codehound` is worth adding when you write async Python, especially around AI SDKs, or want the leak and lifetime checks other linters don't have. [The comparison](https://github.com/kratos0718/codehound/blob/main/docs/COMPARISON.md) goes check by check, including where another tool is the better choice.

It has no dependencies, runs offline, and looks at one file at a time. It doesn't know types, so a client passed in as an argument or created in another module isn't followed.

## Contributing

False positives are the most useful thing you can report: [open an issue](https://github.com/kratos0718/codehound/issues/new/choose) with the code that was wrongly flagged. [`CONTRIBUTING.md`](https://github.com/kratos0718/codehound/blob/main/CONTRIBUTING.md) explains how to add a check, and [`ARCHITECTURE.md`](https://github.com/kratos0718/codehound/blob/main/docs/ARCHITECTURE.md) how the engine works.

## License

MIT © Abhinav Tarigoppula
