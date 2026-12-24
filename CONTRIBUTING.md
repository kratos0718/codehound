# Contributing

## Report a false positive

This is the most useful contribution. Open an issue with the smallest piece of code that is wrongly flagged, and say why it's correct. A link to the real code helps too.

## Set up

```bash
git clone https://github.com/kratos0718/codehound
cd codehound
pip install -e ".[dev]"
pytest -q
codehound scan src
```

codehound supports Python 3.9 and newer and has no runtime dependencies. Please keep it that way.

## Add a check

Open an issue first, so we can agree that the pattern is worth a check. A good one:

- is a bug in nearly every place it appears, not a matter of style
- can be recognized from one file, without knowing types
- isn't already covered well by Ruff, mypy or pyright

Then:

1. Run the buggy code, and make sure it does what you think it does.
2. Add `src/codehound/checks/my_check.py` with a `Check` subclass. Its module docstring is what `codehound explain` prints, so describe the bug and the fix there.
3. Register it in `ALL_CHECKS` in `src/codehound/checks/__init__.py`, and add a row to `docs/CHECKS.md`.
4. Add tests to `tests/test_checks.py` for code that is flagged and for similar correct code that isn't.
5. Scan a few large projects and read every hit. Narrow the check until the correct code is left alone, and mention what you found in the pull request.

When a check can't be sure, it should stay silent. A missed bug costs less than a warning people learn to ignore.

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) explains the engine and its helpers.
