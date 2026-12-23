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

This passes a quick review and works in a demo. It has four bugs:

```python
import asyncio
import time

import requests


async def on_message(url):
    data = requests.get(url).content
    time.sleep(1)
    asyncio.create_task(save(data))


async def save(data, seen=[]):
    seen.append(data)
```

```
$ codehound scan bot.py
bot.py:8:11: CH001 `requests.get()` blocks the event loop inside async function `on_message`; use the async equivalent.
bot.py:9:4: CH001 `time.sleep()` blocks the event loop inside async function `on_message`; use the async equivalent.
bot.py:10:4: CH006 `asyncio.create_task(...)` result is discarded; keep a reference (the loop only holds a weak ref, so the task may be GC'd mid-run).
bot.py:13:26: CH002 Mutable default in `save` is shared across calls; use `None` and create the value inside the body.
```

There are 100 checks, including:

- **Async:** blocking calls, tasks that can be garbage-collected before they finish, coroutines that never run
- **Leaks:** files, sockets, pools and subprocesses that are never closed, `lru_cache` keeping every `self` alive
- **Shared state:** mutable defaults, closures that all see the last loop value
- **Silent failures:** `finally` blocks that swallow exceptions, locks that stay locked after an error

`codehound list` prints all of them.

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

[`FINDINGS.md`](docs/FINDINGS.md) lists what was found, including the false positives and the checks that were dropped. The [paper](https://doi.org/10.5281/zenodo.24367554) covers a study of 29 AI frameworks with the first six checks.

## Usage

```bash
codehound scan src tests/test_api.py     # files or directories
codehound scan src --select CH001,CH006  # only these checks
codehound scan src --exclude migrations  # skip more directories
codehound scan src --format sarif        # or json, csv
codehound scan src --fix                 # rewrite what's safe to rewrite (CH004, CH017)
```

It exits with 1 if it finds something and 0 otherwise. `--exit-zero` turns the 1 into a 0.

To ignore one finding:

```python
time.sleep(1)  # noqa: CH001 - runs at startup, before the loop exists
```

### pre-commit

```yaml
repos:
  - repo: https://github.com/kratos0718/codehound
    rev: v1.16.0
    hooks:
      - id: codehound
```

### GitHub Action

```yaml
- uses: kratos0718/codehound@v1
  with:
    path: src
```

### Configuration

```toml
[tool.codehound]
select = ["CH001", "CH006"]
exclude = ["migrations"]
paths = ["src"]
```

This goes in `pyproject.toml`. Command-line options win over it.

## Should you use it?

Use [Ruff](https://docs.astral.sh/ruff/) first. It's faster, covers far more, and already has some of these checks. `codehound` is worth adding when you write async Python or want the leak and lifetime checks other linters don't have. The [design notes](docs/DESIGN_NOTES.md) go through the overlap check by check.

It has no dependencies, runs offline, and looks at one file at a time. It doesn't know types.

## Contributing

False positives are the most useful thing you can report: [open an issue](https://github.com/kratos0718/codehound/issues/new) with the code that was wrongly flagged. [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) explains how the engine works and how to add a check.

If `codehound` finds a real bug in your code, a star helps other people find it too.

## License

MIT © Abhinav Tarigoppula
