# Development history

How the checks were added and narrowed, up to 1.17. From 1.18.0 on, see [`CHANGELOG.md`](../CHANGELOG.md).

- [x] `await` on a non-awaited coroutine (missing-await detection) — CH007
- [x] PyPI release — `pip install codehound`
- [x] `asyncio.run()` inside a running loop — CH008
- [x] Non-daemon thread started without a join — CH009 (the thread analog of CH006)
- [x] Loop-variable closure capture in lambdas — CH010
- [x] Pre-commit hook — `.pre-commit-hooks.yaml`
- [x] GitHub Action — `action.yml`, uploads SARIF to Code Scanning
- [x] SARIF output — `--format sarif`
- [x] Colored terminal output (auto-disabled for non-TTY / `NO_COLOR`)
- [x] Multi-path `scan` invocation (what the pre-commit hook needs)
- [x] 20 checks — memory leaks (`lru_cache` on methods), floating processes,
      discarded futures, unprotected locks, async properties, unclosed
      sockets, removed-in-3.9/3.10/3.11 stdlib APIs, bare `except:` — CH011-CH020
- [x] 22 checks — removed stdlib modules (`distutils`, PEP 594 "dead
      batteries"), removed `@asyncio.coroutine` decorator — CH021-CH022
- [x] 28 checks — removed stdlib functions, deprecated unittest aliases,
      `is`-literal comparisons, mutable class attributes, unwaited
      subprocesses, floating timers — CH023-CH028
- [x] 31 checks — `finally:` blocks that swallow exceptions, `lru_cache`
      on async functions, unclosed `multiprocessing.Pool` — CH029-CH031
- [x] Inline `# noqa` / `# noqa: CH001` suppression
- [x] `[tool.codehound]` project config in `pyproject.toml` (`select`,
      `exclude`, `paths` — Python 3.11+ to load, every flag still works
      without it on 3.9/3.10)
- [x] `--fix` — CH017, and CH004 only inside `async def` (CH002/CH003
      turned out to need judgment calls or import-injection this tool
      won't guess at, so they stay detection-only; see docs/ARCHITECTURE.md)
- [x] Parallelize scanning across files for large codebases — a full
      HuggingFace transformers scan went from 57s to 12s (measured,
      byte-identical output verified against the sequential run)
- [x] 33 checks — nested-`def` loop-closure capture alongside lambdas
      (CH010, same shape as bugbear's B023), nondeterministic default
      arguments, multi-character `.strip()` arguments — CH032-CH033
- [x] 36 checks — raising a literal instead of an exception, an empty
      `except ()` tuple that can never match, direct `os.environ`
      reassignment that doesn't sync the real environment — CH034-CH036
- [x] 39 checks — a bare comparison/literal/pure-call statement that
      discards its result, a lock constructed inline that can never
      be shared — CH037-CH039
- [x] 50 checks — too-broad `pytest.raises`, an empty `contextlib.suppress()`,
      duplicate except handlers/dict keys/set values, NaN equality,
      a missing `nonlocal`, unprotected `@contextmanager` cleanup, an
      always-true tupled `assert`, a `@staticmethod` reading `self`,
      a dict comprehension key that never varies — CH040-CH050
- [x] 60 checks — mutating a dict/list/set while iterating over it,
      forwarding `*args`/`**kwargs` without the unpacking star, the
      `[[0] * cols] * rows` aliasing trap, `__slots__` classes that still
      reach for `self.__dict__`, a duplicate `with ... as` target, a
      `Path` join a literal secretly resets to absolute, replaying an
      exhausted generator, an argparse flag `default`d to its own
      effect, a decorator that builds its wrapper and never hands it
      back, and the broken pre-ternary `and`/`or` idiom — CH051-CH060
- [x] 70 checks — a regex pattern with a literal backspace byte instead of
      a raw `\b`, `@total_ordering` missing the `__eq__` it needs to
      derive correct comparisons, piping an infinite `itertools.cycle`
      into something that tries to consume it in full, a bare coroutine
      inside `asyncio.wait([...])`, `dict.fromkeys` aliasing one value
      across every key, `os.path.join`'s absolute-literal reset, a
      `NamedTuple` field with a mutable default, a logging `extra={}`
      key that collides with a `LogRecord` attribute, a `ContextVar`
      mutated in place on `.get()`, and a `threading.local` subclass
      leaking a class-level mutable attribute across every thread —
      CH061-CH070
- [x] 88 checks — `@abstractmethod` with no `ABCMeta` to enforce it (real
      hits across 17 projects), a decorator's wrapper missing
      `@functools.wraps` (real hits across 17 more), dataclass/NamedTuple
      field ordering, `__slots__` conflicting with a class variable,
      Python 2 dunders (`__nonzero__`, `__unicode__`) that Python 3
      silently never calls, a `defaultdict` subscript read inside an
      `if` inserting the key as a side effect, `json.dumps()` on a raw
      `datetime`, a weakref to an object with no other reference,
      `itertools.tee`'s original iterator reused, and a regex flag
      landing in `re.sub`'s `count` slot instead of `flags` — CH071-CH088
- [x] 100 checks — `__hash__` using a field `__eq__` doesn't compare
      (real hit in semantic-kernel), `__exit__` unconditionally
      suppressing every exception, `str`/`bytes` mixed into the same
      `.join()`, `Path.write_text()`/`write_bytes()` given the wrong
      type, `asyncio.to_thread()` given an async function (only
      constructs the coroutine, never runs it), the same keyword passed
      both directly and through a `**`-unpacked dict, a lambda target on
      a spawn/forkserver multiprocessing context, `__post_init__` on a
      class nothing calls it on, `raise NotImplemented` instead of
      `NotImplementedError`, two `__slots__`-declaring bases colliding,
      `str.maketrans()` with mismatched-length arguments, and `__iter__`
      returning `self` with no `__next__` — CH089-CH100
- [x] 104 checks — a `@x.setter`/`@x.deleter` where `x` was never bound
      as a property earlier in the class (inheriting one from a base
      doesn't help either), `@total_ordering` with none of the four
      ordering dunders defined, `__slots__` given a non-identifier
      string (Python treats it as one slot name, not a delimited list),
      and `dataclasses.field(default=[])` instead of `default_factory`
      — CH101-CH104. Also fixed a real precision gap in CH081 (slots
      conflicting with a class variable): it only checked plain
      assignments, missing the identical conflict a same-named method
      or `@property` raises.
- [x] Fixed a false positive in CH005 (unclosed file handle): it only
      recognized `name.close()` called directly, missing the deferred
      idiom `closer = name.close` extracted now and invoked as
      `closer()` later — the exact pattern in CPython's vendored
      `lib2to3.pgen2.ParserGenerator.__init__`, found while scanning
      `black`'s copy of it.
- [x] Fixed two false positives in CH091 (hash/eq field mismatch), both
      found scanning `redis-py`: an `__eq__` that's an `@abstractmethod`
      stub (`AbstractRetry`) carries no information about what a real
      subclass override will compare, so it's skipped now instead of
      being treated as "compares zero fields"; an `__eq__` defined as
      `return hash(self) == hash(other)` (`CacheEntry`) is
      self-consistent by construction — there's no separate field list
      for it to fall out of sync with — and is recognized as such rather
      than flagged for "comparing nothing."
- [x] Fixed a false positive in CH090 (`__exit__` unconditionally
      returns `True`): flask's `_CollectErrors.__exit__` does exactly
      that, but only after appending the exception to `self.errors` for
      a separate `raise_any()` call to re-raise as a group later — a
      deliberate collect-and-defer pattern, not a silent swallow. Now
      skipped when the exception value is captured into an attribute or
      appended to a container anywhere in the method.
- [x] Fixed a false positive in CH081 (slots conflicting with a class
      variable): `'__dict__'` and `'__weakref__'` in `__slots__` don't
      create normal slot descriptors - they just re-enable an instance
      dict / weakref support - so a same-named class attribute or
      property never conflicts. Found via celery's `Proxy`, which defines
      a `__dict__` property alongside `'__dict__'` in its `__slots__`.
- [x] Fixed a false positive in CH007 (unawaited coroutine): a decorator
      can replace what calling an `async def` returns - textual's `@work`
      turns an async method into a sync call that schedules a Worker -
      so an async def is now only treated as a plain coroutine function
      when every decorator on it is known not to change that
      (`staticmethod`, `classmethod`, `abstractmethod`, `override`,
      `final`, `wraps`).
- [x] Narrowed CH052 (forwarded without unpacking): the starred
      companion argument now has to be the enclosing function's *own*
      other variadic (the real `func(*args, kwargs)` wrapper typo), not an
      unrelated starred local - celery's `apply_async((id, body), kwargs,
      **routing_options)` passes `kwargs` positionally on purpose.
      Documented a known limitation alongside it: `super().__init__(args,
      **kwargs)` feeding click's `param_decls` is syntactically identical
      to the typo and still flags; only the callee's signature can tell.
- [x] Fixed a false positive in CH014 (unprotected lock acquire): a
      release inside `except BaseException:`/bare `except:` that re-raises
      covers every failure path the way `finally:` would, and is the only
      correct spelling when the success path deliberately hands the held
      lock to the caller for a later release - urllib3's HTTP/2 probe cache
      (`acquire_and_get` / `set_and_release`) does exactly this.
- [x] Fixed a false positive in CH062 (`@total_ordering` without
      `__eq__`): when an ordering method compares `id(...)` values, the
      ordering is identity-based on purpose and the default identity
      `__eq__` is exactly consistent with it - kombu's timer `Entry` orders
      by `id(self) < id(other)` specifically to avoid ordering by hash.
- [x] Fixed a false positive in CH075 (`__repr__` recursing through
      `str(self)`): `fmt.format(self)` now only flags when a replacement
      field renders `self` bare (`{0}`, `{}`, `{0!r}`); `{0.hostname}` /
      `{0[key]}` only read into it. Format strings are resolved from a
      literal or a module-level constant, and skipped when unresolvable.
      Found via five celery/kombu `__repr__`s like `R_WORKER.format(self)`.
- [x] Fixed a false positive in CH085 (decorator missing
      `functools.wraps`): a decorator *call* on the inner wrapper that is
      handed the wrapped callable (`@_wraps_async(fn)`) is the `wraps(fn)`
      contract under another name - trio's Path wrappers use exactly this,
      calling `update_wrapper()` inside the helper.
