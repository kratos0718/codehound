# The checks

`codehound explain CH001` prints the full reasoning behind any of these in your terminal. [`FINDINGS.md`](FINDINGS.md) records where each one was found and which false positives shaped it.

| Code | Name | What it catches | Found in the wild |
|------|------|-----------------|-------------------|
| **CH001** | `blocking-call-in-async` | A synchronous blocking call (`time.sleep`, `requests.*`, `subprocess.*`, or a synchronous SDK client such as `openai.OpenAI`) inside an `async def` — it freezes the **entire** event loop, stalling every other coroutine. | agno Couchbase vector store (`time.sleep` in an `async` collection-overwrite path) |
| **CH002** | `mutable-default-argument` | `def f(x=[])` — the default is created once and shared across every call, silently leaking state. (flake8-bugbear B006) | agno toolkits; mem0 proxy & embedder configs |
| **CH003** | `deprecated-datetime-utcnow` | `datetime.utcnow()` / `utcfromtimestamp()` — deprecated since 3.12, returns a naive datetime that lies about its timezone. | crewAI memory subsystem (9 sites, 4 files) |
| **CH004** | `deprecated-get-event-loop` | `asyncio.get_event_loop()` outside a running loop — deprecated since 3.10. | crewAI structured-tool / Snowflake search tool |
| **CH005** | `unclosed-file-handle` | `f = open(...)` with no `with` and no matching `.close()` — leaks descriptors until `RLIMIT_NOFILE` is exhausted. | agno `OpenAITools.transcribe_audio` |
| **CH006** | `floating-task` | `asyncio.create_task(...)` whose result is discarded — the loop keeps only a *weak* reference, so the task can be GC'd before it finishes. (Ruff RUF006) | hardening rule — the most under-caught async bug |
| **CH007** | `unawaited-coroutine-call` | `foo()` where `foo` is `async def`, called as a bare statement — no `await`, no scheduling. The coroutine object is created and dropped; the body **never runs at all**. | hardening rule — see below |
| **CH008** | `asyncio-run-in-running-loop` | `asyncio.run(...)` called from inside an `async def` — always raises `RuntimeError`, immediately, every time. | hardening rule — zero corpus hits (see below) |
| **CH009** | `floating-thread` | A non-daemon `threading.Thread` that's `.start()`ed but never `.join()`ed — the thread analog of CH006. | hardening rule — see below |
| **CH010** | `loop-closure-capture` | A `lambda` *or* nested `def` inside a `for` loop (or comprehension) that's *stored* (appended, assigned, returned) and captures the loop variable by reference — every stored instance ends up sharing the loop's **final** value. | **accelerate** (HuggingFace) — `MegatronEngine.get_module_config`'s `param_sync_func` list, PR #4273 |
| **CH011** | `lru-cache-on-method` | `@lru_cache`/`@cache` decorating an instance method — the cache holds a strong reference to `self` forever, so every instance that ever calls the method leaks for the process lifetime. | **optuna** — `_FanovaTree`'s node-lookup methods leaked every tree built for a `get_param_importances()` call; **llama_index** — `VectaraIndex._get_corpus_key` leaked the index *and* broke its own `__del__`-based HTTP session cleanup; **litellm** — `Router._cached_get_model_group_info` leaked every `Router` even after its own documented `discard()` cleanup |
| **CH012** | `floating-process` | A non-daemon `multiprocessing.Process` that's `.start()`ed but never `.join()`ed — the process analog of CH009. | hardening rule |
| **CH013** | `discarded-future` | `ThreadPoolExecutor`/`ProcessPoolExecutor.submit(...)` called as a bare statement — the returned `Future` (and any exception raised inside the submitted work) is silently discarded. | hardening rule — real hits in litellm, accelerate, langchain |
| **CH014** | `unprotected-lock-acquire` | `lock.acquire()` outside a `with`, whose matching `.release()` isn't inside a `finally:` — an exception between acquire and release deadlocks every future caller of that lock. | hardening rule — real hits in vllm, accelerate, torchtune |
| **CH015** | `async-property` | `@property`/`@cached_property` wrapping an `async def` — accessing the attribute hands back an un-awaited coroutine object, not the value. | hardening rule |
| **CH016** | `unclosed-socket` | `socket.socket(...)` stored without a context manager or matching `.close()` — the socket analog of CH005; leaks the file descriptor. | hardening rule |
| **CH017** | `collections-abc-import` | `from collections import Mapping` (or `Sequence`, `Iterable`, …) — the ABCs were removed from `collections` itself in Python 3.10; they live in `collections.abc`. | hardening rule |
| **CH018** | `removed-asyncio-task-methods` | `asyncio.Task.current_task()` / `.all_tasks()` — both removed in Python 3.9; use `asyncio.current_task()` / `asyncio.all_tasks()`. | hardening rule |
| **CH019** | `removed-getargspec` | `inspect.getargspec(...)` — removed in Python 3.11 after a decade-plus deprecation; use `inspect.signature(...)`. | hardening rule |
| **CH020** | `bare-except` | A bare `except:` (or unused `except BaseException:`) — also catches `KeyboardInterrupt`/`SystemExit`, so Ctrl-C stops working and `sys.exit()` gets silently absorbed. | hardening rule — real hits in agno, llama_index, marimo, litellm |
| **CH021** | `removed-stdlib-module` | `import distutils` (removed 3.12) or any of the 19 PEP 594 "dead battery" modules (`cgi`, `imghdr`, `telnetlib`, `nntplib`, …, removed 3.13) — `ImportError` the moment the module loads. | hardening rule — real hit in agno (already guarded, see below) |
| **CH022** | `removed-asyncio-coroutine-decorator` | `@asyncio.coroutine` — removed in Python 3.11 after a generator-based-coroutine bridge that predates `async def`; `AttributeError` the moment the decorator line runs. | hardening rule |
| **CH023** | `removed-stdlib-attribute` | A specific removed function on a module that still imports fine — `time.clock()` (3.8), `platform.linux_distribution()`/`.dist()` (3.8), `cgi.escape()` (3.8), `base64.encodestring()`/`.decodestring()` (3.9). | hardening rule — real hit in scikit-learn |
| **CH024** | `unittest-deprecated-alias` | `self.assertEquals(...)`/`self.failUnless(...)` and a dozen other legacy `unittest.TestCase` aliases — removed in Python 3.12. | hardening rule |
| **CH025** | `is-literal-comparison` | `x is 1000` / `x is not "foo"` — `is` checks identity, not equality; relies on CPython's small-int caching / string interning, neither guaranteed. (pyflakes F632) | hardening rule — real false positive fixed in litellm's own code, see below |
| **CH026** | `mutable-class-attribute` | `class C: items = []` mutated via `self.items.append(...)` without ever being reassigned per instance — every instance shares and mutates the *same* list. | **vllm**, **llama_index**, **optuna**, **transformers** — see below |
| **CH027** | `unwaited-subprocess` | `subprocess.Popen(...)` never `.wait()`ed/`.communicate()`d with, and not context-managed — risks a zombie process and a full pipe buffer deadlocking the child. | hardening rule — real hit in dspy (already handled, see below) |
| **CH028** | `floating-timer` | `threading.Timer(...)` started but never `.cancel()`ed or handed off — nothing can stop the callback from firing later, on stale context. | hardening rule — real hits in marimo, transformers |
| **CH029** | `finally-swallows-exception` | `return`/`break`/`continue` in a `finally:` block silently discards any exception from the `try:` — the caller never sees it. | hardening rule — real hits in letta |
| **CH030** | `lru-cache-on-async-function` | `@lru_cache`/`@cache` on `async def` caches the coroutine *object*, not its result — the second call with the same arguments crashes. | hardening rule |
| **CH031** | `unclosed-pool` | `multiprocessing.Pool()` never `.close()`d/`.terminate()`d — worker processes leak for the life of the parent. | hardening rule |
| **CH032** | `nondeterministic-default-argument` | A default argument computed from `time.time()`/`datetime.now()`/`random.random()`/`uuid.uuid4()` etc. — evaluated once at definition time, so every call using the default gets the *same* value forever. (inspired by flake8-bugbear B008, narrowed to a curated function list — see below) | hardening rule — real hit in litellm (`BudgetManager.create_budget`'s `created_at=time.time()` default) |
| **CH033** | `strip-multichar-argument` | `.strip()`/`.lstrip()`/`.rstrip()` called with a multi-character string that contains a letter or digit — `str.strip(chars)` removes any of those *characters*, not the substring, from each end. (inspired by flake8-bugbear B005, narrowed to skip punctuation-only character sets — see below) | hardening rule — real hit in huggingface_hub (SSE parsing: `line.lstrip("data:").rstrip("/n")`, the second almost certainly meant `"\n"`) |
| **CH034** | `raise-literal` | `raise "some error"` / `raise None` / `raise (1, 2)` — raising anything that isn't an exception instance always fails with a *different*, unrelated `TypeError` at the exact moment something has already gone wrong. (flake8-bugbear B016) | hardening rule — real hit in llama_index (an `ImportError` fallback that raises a bare string instead) |
| **CH035** | `empty-except-tuple` | `except ():` — an empty tuple matches nothing, so the handler can never run; every exception still propagates past it. (flake8-bugbear B029) | hardening rule — zero corpus hits (see below) |
| **CH036** | `environ-reassignment` | `os.environ = {...}` rebinds the name but doesn't call `putenv`/`unsetenv` — the real process environment (what child processes and C-level `getenv` see) stays unchanged. (flake8-bugbear B003) | hardening rule — real hit in HuggingFace `datasets` (a multiprocessing restore that silently doesn't reach spawned worker processes) |
| **CH037** | `pointless-comparison-statement` | A bare `x == 5` on its own line computes a boolean and discards it — almost always a typo for `=` or a missing `assert`. (flake8-bugbear B015) | hardening rule — zero corpus hits |
| **CH038** | `useless-expression-statement` | A literal or a call to a known-pure builtin (`len`, `sorted`, `isinstance`, …) used as a bare statement has no effect. (flake8-bugbear B018, narrowed twice after real corpus false positives — see below) | hardening rule — real hits in mlflow and vllm (`all(<generator that validates/runs work per item>)` discarded — `all` short-circuits on the first falsy result, silently skipping every item after it) |
| **CH039** | `lock-constructed-inline` | `with threading.Lock():` constructs a brand-new lock nothing else can ever reference — it can never be contended, so it never actually synchronizes anything. Not from bugbear/pylint/Ruff as far as this project could find — its own idea, same family as CH009/CH012/CH028/CH031. | hardening rule — zero corpus hits; verified directly (5 threads under a per-call fresh lock ran fully concurrently, not serialized) |
| **CH040** | `assert-raises-too-broad` | `pytest.raises(Exception)`/`self.assertRaises(Exception)` also catches an `AssertionError` from anything else inside the block — broken code under test can still report as a passing test. (flake8-bugbear B017) | hardening rule — real hits in AutoGPT's test suite |
| **CH041** | `suppress-empty` | `contextlib.suppress()` with no arguments suppresses nothing — every exception still propagates past it. (flake8-bugbear B022) | hardening rule — zero corpus hits |
| **CH042** | `duplicate-except-handler` | The same exception type listed twice in one `try` (across handlers or within one tuple) — the later occurrence is unreachable dead code. (flake8-bugbear B025) | hardening rule — zero corpus hits |
| **CH043** | `nan-equality-comparison` | `==`/`!=` against a NaN literal (`float('nan')`, `math.nan`) always evaluates the same way regardless of the other operand — NaN compares unequal to everything, including itself. | hardening rule — zero corpus hits |
| **CH044** | `augassign-without-nonlocal` | `count += 1` inside a nested function, without `nonlocal count` — reads `count` before it's ever locally assigned, crashing with `UnboundLocalError` on the very first call. | hardening rule — zero corpus hits; verified directly |
| **CH045** | `duplicate-dict-key` | The same key written twice in one dict literal — the earlier entry is silently overwritten, not merged. Matches by real runtime equality (`1`/`1.0`/`True` collide as one key, same as Python itself). | hardening rule — real hit in llama_index (`"url"` key duplicated, likely masking a missing field) |
| **CH046** | `duplicate-set-value` | The same value written twice in one set literal — the duplicate silently collapses away. | hardening rule — real hit in transformers (a Unicode whitespace-normalization set with several visually-indistinguishable duplicate characters) |
| **CH047** | `contextmanager-yield-unprotected` | `@contextmanager`'s cleanup code after `yield`, with no `try:`/`finally:`, doesn't run if the `with`-block body raises — the exact inverse of what a context manager is for. Not from bugbear/pylint/Ruff — this project's own idea. | hardening rule — real hits in litellm (a transaction that never commits *or* rolls back on error), peft (a leaked environment-variable override), agno (leaked MCP/httpx connections on app-lifespan errors), mlflow (metrics never flushed) |
| **CH048** | `assert-on-tuple` | `assert (x, "message")` is always true — it's a non-empty tuple, not a condition-plus-message; CPython's own compiler already emits a `SyntaxWarning` for this, easy to miss in real CI output. (pyflakes F631) | hardening rule — zero corpus hits |
| **CH049** | `staticmethod-references-self` | A `@staticmethod` body reads `self`/`cls`, which a static method never binds to anything — crashes with `NameError` on every call. | hardening rule — zero corpus hits after two real false-positive shapes were fixed (see below) |
| **CH050** | `static-dict-comprehension-key` | A dict comprehension's key never references its own loop variable (or a walrus bound in its own `if` clause) — every iteration overwrites the same key, so only the last item survives. (flake8-bugbear B035) | hardening rule — one plausible hit in AutoGPT, honestly ambiguous (see below) |
| **CH051** | `mutation-during-iteration` | A dict/list/set is mutated while a loop iterates directly over it — a dict/set raises `RuntimeError` immediately, a list silently skips elements. Not from bugbear/pylint/Ruff — this project's own idea. | hardening rule — 4 real hits (mlflow, litellm, transformers ×2) after excluding same-key updates, a mutation immediately followed by `break`, and list `.append()`/`.extend()` (see below) |
| **CH052** | `forwarded-without-unpacking` | A function's own `*args`/`**kwargs` is passed to a call that already unpacks something else with a star, but without its own matching star — silently forwarded as one extra positional value instead of being unpacked. | hardening rule — zero corpus hits after excluding `len(args)`-style lone usage (over 2,000 false positives on the first pass) and the `dict(kwargs, **more)` merge idiom (see below) |
| **CH053** | `aliased-list-multiplication` | `[mutable_literal] * n` repeats the same object reference `n` times, not `n` independent copies — the classic `grid = [[0] * cols] * rows` 2D-init trap. Only fires when the result is later indexed and mutated cell-by-cell. | hardening rule — zero corpus hits after excluding the harmless `[[metadata]] * batch_size`-then-never-mutated idiom, which was 58 of 58 initial hits in transformers alone (see below) |
| **CH054** | `slots-blocks-dict` | A class with `__slots__` (no `__dict__`) also reads `self.__dict__` directly or uses `@cached_property`, both of which need a per-instance `__dict__` — raises on first access, not at class definition. | hardening rule — one real hit in pydantic's own base `__repr_args__`, after excluding a `hasattr(self, '__dict__')`-guarded access and classes with a custom base (see below) |
| **CH055** | `duplicate-with-target` | The same `as` name is bound twice in one `with` statement — the second context manager silently overwrites the name before the first is ever used. Not from bugbear/pylint/Ruff — this project's own idea. | hardening rule — zero corpus hits |
| **CH056** | `path-absolute-literal-join` | Joining a `pathlib.Path` with a string literal that starts with `/` discards everything joined so far — `Path('/a') / '/b'` is `Path('/b')`, not `Path('/a/b')`. | hardening rule — zero corpus hits |
| **CH057** | `reused-exhausted-iterator` | A generator/`map`/`filter`/`zip` result is consumed by two separate terminal operations (`list`, `sum`, a `for` loop, ...) — the second one gets nothing, since a one-pass iterator can't be replayed. | hardening rule — zero corpus hits |
| **CH058** | `argparse-store-true-default` | `action='store_true'` paired with `default=True` (or `store_false`/`default=False`) makes the flag a permanent no-op — there is no way to pass it and get the other value. | hardening rule — 2 real hits (litellm, transformers) |
| **CH059** | `decorator-missing-return` | A `@functools.wraps`-wrapped inner function is built but never mentioned again anywhere in the outer function — not returned, not assigned, not attached to anything. | hardening rule — zero corpus hits after excluding four legitimate installation shapes: a ternary between two wrapped inners, reassignment to another name before returning, direct attribute assignment, and a sibling wrapped helper called by another wrapper (see below) |
| **CH060** | `falsy-and-or-ternary` | `(cond and a) or b` silently picks `b` when `a` is a falsy literal, even when `cond` is true — the pre-ternary `and`/`or` idiom, broken exactly the way real conditional expressions exist to fix. | hardening rule — zero corpus hits |
| **CH061** | `regex-backspace-escape` | A regex pattern string contains a literal backspace byte — almost always `\b` written without an `r''` prefix, so Python turned it into a backspace character before the regex engine ever saw it, silently breaking the word-boundary match. Not from bugbear/pylint/Ruff, and not caught by flake8's own invalid-escape warning either, since `\b` **is** a valid Python escape. | hardening rule — zero corpus hits |
| **CH062** | `total-ordering-missing-eq` | A class decorated with `@functools.total_ordering` defines no `__eq__` of its own — it silently falls back to identity-based equality, so two instances with equal data compare unequal, and every comparison method derived from that inherits the wrong answer. | hardening rule — zero corpus hits |
| **CH063** | `unbounded-cycle-consumption` | `itertools.cycle(...)` passed directly to `list`/`sum`/`sorted`/etc. — `cycle` is infinite by definition, so anything that tries to consume it in full hangs forever instead of raising. | hardening rule — zero corpus hits |
| **CH064** | `asyncio-wait-bare-coroutine` | A bare coroutine call inside `asyncio.wait([...])` instead of a Task — deprecated since 3.8, a hard `TypeError` on 3.11+; verified directly against Python 3.13. | hardening rule — zero corpus hits |
| **CH065** | `dict-fromkeys-mutable-default` | `dict.fromkeys(keys, mutable_value)` assigns the *same* object to every key, not a copy per key — the same root cause as a mutable default argument (CH002), one call away. | hardening rule — zero corpus hits |
| **CH066** | `os-path-join-absolute-literal` | `os.path.join(base, '/literal', ...)` restarts from the absolute-looking literal, discarding `base` and everything before it — the `os.path` sibling of CH056's `pathlib.Path` version. | hardening rule — zero corpus hits |
| **CH067** | `namedtuple-mutable-default` | A `typing.NamedTuple` field with a mutable literal default is shared by every instance that doesn't override it — `NamedTuple` defaults work like an ordinary function's, unlike a `pydantic.BaseModel` field default, which this project's own findings log documents as correctly copied per instance. | hardening rule — real hit in optuna |
| **CH068** | `logging-extra-reserved-key` | A logging call's `extra={}` dict uses a key that's already a `LogRecord` attribute (`name`, `message`, `module`, ...) — raises `KeyError` the moment that specific call actually fires, which is easy to leave unexercised if the logger's level normally filters it out. | hardening rule — real hit in litellm |
| **CH069** | `contextvar-mutable-default` | A `contextvars.ContextVar`'s mutable default is mutated directly on `.get()` elsewhere in the file — every context that never calls `.set(...)` first shares that same object, defeating the point of a context variable. Only fires with proof of an actual in-place mutation; the first corpus scan's real hits (letta, llama_index, qdrant-client, pydantic-ai) all turned out to already use the correct copy-then-`.set()` pattern (see below). | hardening rule — zero corpus hits after narrowing |
| **CH070** | `threading-local-mutable-class-attr` | A `threading.local` subclass's class-level mutable attribute is looked up on the class itself, the same for every thread — silently defeating the one thing `threading.local` exists to guarantee. | hardening rule — zero corpus hits |
| **CH071** | `weakref-to-ephemeral-object` | `weakref.ref()`/`.proxy()` targets an object constructed inline as its own argument — nothing else holds a reference, so it can be collected before the weakref is ever used, and calling it back returns `None` silently forever. | hardening rule — zero corpus hits |
| **CH072** | `itertools-tee-original-reused` | The original iterator passed to `itertools.tee()` is iterated again afterward, silently desyncing every tee'd copy and dropping elements from all of them. | hardening rule — zero corpus hits |
| **CH073** | `str-on-bytes` | `str()` on a bytes literal or `.encode()` result produces the `b'...'` repr, not decoded text — the classic Python 2→3 porting bug. | hardening rule — zero corpus hits |
| **CH074** | `empty-literal-sequence-crash` | `random.choice`, `max`/`min` without `default=`, `functools.reduce` without an initial value, or `statistics.mean`/`median`/etc. called on a literal empty sequence — always raises, no code path where the constant becomes non-empty. | hardening rule — zero corpus hits |
| **CH075** | `repr-calls-str-recursion` | `__repr__` calls `str(self)` (or formats `self` directly) with no `__str__` defined and no base class — `object`'s default `__str__` falls back to `__repr__`, so this recurses infinitely on every call. | hardening rule — zero corpus hits |
| **CH076** | `duplicate-method-definition` | The same method name is defined twice, directly, in one class body — the second silently replaces the first, leaving the earlier one as dead code. | hardening rule — real hit in mlflow (`_Trace.get_artifact_root` defined twice) |
| **CH077** | `abstractmethod-without-abc` | `@abstractmethod` on a class with no base classes and no `metaclass=ABCMeta` does nothing — there's no enforcement mechanism, so subclasses that never implement it instantiate without error. | hardening rule — real hits across 17 projects (AutoGPT, mlflow, letta, vllm, and others) |
| **CH078** | `frozen-dataclass-post-init-mutation` | `self.x = ...` inside `__post_init__` of a `@dataclass(frozen=True)` class raises `FrozenInstanceError` — frozen blocks assignment even from its own `__post_init__`. | hardening rule — zero corpus hits |
| **CH079** | `dataclass-non-default-after-default` | A `@dataclass` field with no default is declared after one that has a default — raises `TypeError` at import time. | hardening rule — zero corpus hits after excluding `field(init=False)`, `ClassVar` fields, the `KW_ONLY` sentinel, and class-level `kw_only=True`/`init=False` (see below) |
| **CH080** | `namedtuple-non-default-after-default` | A `typing.NamedTuple` field with no default is declared after one that has a default — raises `TypeError` at import time, the `NamedTuple` sibling of CH079. | hardening rule — zero corpus hits |
| **CH081** | `slots-conflicts-class-variable` | A name in `__slots__` also has a class-level value assignment — raises `ValueError` at import time. | hardening rule — zero corpus hits after excluding classes with a custom `metaclass=` |
| **CH082** | `python2-removed-dunder` | A Python 2 special method (`__nonzero__`, `__unicode__`, `__cmp__`, `__div__`, `__getslice__`, ...) is defined — Python 3 never looks it up, silently dead code that raises no warning. | hardening rule — zero corpus hits |
| **CH083** | `json-dumps-datetime` | `json.dumps()`/`.dump()` is given a `datetime`/`date` object built inline, with no `default=`/`cls=` to handle it — raises `TypeError`. | hardening rule — zero corpus hits |
| **CH084** | `defaultdict-read-creates-key` | A `defaultdict` subscript used directly as an `if`/`while` condition's test silently inserts the key as a side effect of the read. | hardening rule — real hit in optuna |
| **CH085** | `decorator-missing-functools-wraps` | A decorator's inner wrapper calls the wrapped function (forwarding its own args/kwargs through) but has no `@functools.wraps` or equivalent — the decorated function silently loses its own `__name__`/`__doc__`/`__module__`. | hardening rule — real hits across 17 projects (AutoGPT, vllm, and others) |
| **CH086** | `deepcopy-self-with-lock` | `copy.deepcopy(self)` inside a class that constructs a `threading.Lock`/`RLock`/`Condition`/etc. as an instance attribute — always raises `TypeError`, locks can't be pickled or deep-copied. | hardening rule — zero corpus hits |
| **CH087** | `enumerate-start-offset-reindex` | `enumerate(seq, start=N)`'s offset counter is used to re-index the same `seq` — the counter is offset, but `seq` is still walked 0-indexed, so this reads the wrong element and eventually raises `IndexError`. | hardening rule — zero corpus hits |
| **CH088** | `regex-flags-passed-as-count` | A `re.X` flag (`re.IGNORECASE`, ...) passed positionally to `re.sub`/`re.subn`/`re.split` lands in the `count`/`maxsplit` slot instead of `flags` — silently ignored, replacement/splitting just stops early instead. | hardening rule — zero corpus hits |
| **CH089** | `bytes-str-join-mismatch` | `str.join()` given a list of bytes, or `bytes.join()` given a list of strings — `join()` never mixes the two families, always raises `TypeError`. | hardening rule — zero corpus hits |
| **CH090** | `exit-returns-true-unconditionally` | `__exit__`/`__aexit__` always returns `True` with no branch on the exception type — silently suppresses every exception the `with` block ever raises, not just ones it's meant to handle. | hardening rule — zero corpus hits |
| **CH091** | `hash-eq-field-mismatch` | `__hash__` uses a field `__eq__` doesn't compare — two instances `__eq__` considers equal can hash differently, breaking set/dict lookups for them. | hardening rule — real hit in semantic-kernel |
| **CH092** | `path-write-type-mismatch` | `Path.write_text()` given bytes, or `Path.write_bytes()` given a string — neither encodes/decodes implicitly, always raises `TypeError`. | hardening rule — zero corpus hits |
| **CH093** | `asyncio-to-thread-async-function` | `asyncio.to_thread()` given an async function — it only constructs a coroutine object in the worker thread, never runs its body, and the result is a never-awaited coroutine. | hardening rule — zero corpus hits |
| **CH094** | `duplicate-kwarg-via-dict-unpack` | A call passes the same keyword both explicitly and through a `**`-unpacked dict literal — both target the same parameter, raising `TypeError`. | hardening rule — zero corpus hits |
| **CH095** | `multiprocessing-spawn-lambda-target` | A `spawn`/`forkserver` multiprocessing context given a lambda as `target=`/`initializer=` — spawn pickles the target to hand it to the new interpreter, and a lambda can never be pickled. | hardening rule — zero corpus hits |
| **CH096** | `post-init-on-non-dataclass` | `__post_init__` defined on a class with no decorator, no base, and no `@dataclass`-decorated subclass inheriting it — nothing ever calls it, silently dead code. | hardening rule — zero corpus hits |
| **CH097** | `raise-not-implemented-singleton` | `raise NotImplemented` raises the singleton value, not an exception — always raises `TypeError` instead of the intended `NotImplementedError`. | hardening rule — zero corpus hits |
| **CH098** | `multiple-slots-layout-conflict` | A class inherits from two or more bases that each declare a non-empty `__slots__` — CPython can only graft one instance layout per class, raises `TypeError` at import time. | hardening rule — zero corpus hits |
| **CH099** | `maketrans-mismatched-length` | `str.maketrans(a, b)` with two literal strings of different lengths — the two-argument form pairs them up by index, always raises `ValueError`. | hardening rule — zero corpus hits |
| **CH100** | `iter-returns-self-no-next` | `__iter__` returns `self`, but the class defines no `__next__` — `iter()` succeeds, but the first `next()` call raises `TypeError`. | hardening rule — zero corpus hits |
| **CH101** | `setter-before-property` | `@x.setter`/`@x.deleter` where `x` was never bound as a property earlier in the same class — inheriting one from a base doesn't help either — always raises `NameError`. | hardening rule — zero corpus hits |
| **CH102** | `total-ordering-no-methods` | `@functools.total_ordering` with none of `__lt__`/`__le__`/`__gt__`/`__ge__` defined — `__eq__` alone isn't enough — always raises `ValueError` at class-decoration time. | hardening rule — zero corpus hits |
| **CH103** | `slots-non-identifier-string` | `__slots__` assigned a bare string that isn't itself one valid identifier (e.g. `'foo bar'`, mimicking `namedtuple`'s field-string convention) — Python treats a string as one slot name, not a delimited list — always raises `TypeError`. | hardening rule — zero corpus hits |
| **CH104** | `dataclass-field-mutable-default` | `dataclasses.field(default=[])`/`{}`/`set()` given directly instead of `default_factory` — always raises `ValueError` the moment the dataclass is defined. | hardening rule — zero corpus hits |

## Notes on individual checks

CH007-CH031 don't have found-and-merged bugs behind all of them the way
CH001-CH006 do - most are hardening rules for well-known Python
correctness gotchas rather than something this project personally
tracked down first. CH010 and CH011 are the exceptions: both found
genuine bugs on their own, in HuggingFace's `accelerate`, optuna, and
llama_index - see below. Building CH007-CH010 surfaced real false
positives, each one fixed before shipping:

- **CH007** (agno): a bare `self.foo()` call matched against an unrelated
  same-named `async def foo` on a *different* class (agno's own
  sync/async "twin method" convention, e.g. `ZepTools`/`ZepAsyncTools`),
  and a plain callable parameter shadowed by an unrelated same-named
  async function hundreds of lines away in the same file.
- **CH009** (llama_index): a thread handed off through a *different*
  object's attribute, not `self` - `chat_response.write_response_to_history_thread
  = thread`, with `chat_response` itself returned and the thread joined
  later once the caller finishes consuming the stream.
- **CH010** (marimo): `sorted(rows, key=lambda row: row[sort_arg.by])`
  inside `for sort_arg in ...` - the lambda references the loop variable,
  but `sorted()` calls it *immediately*, synchronously, before the next
  iteration moves `sort_arg` on. Nothing outlives the iteration. This
  reshaped the check entirely: it now only fires when a lambda is
  directly *stored* (`.append(...)`, assignment, `return`), not merely
  passed as a callback argument to something that consumes it on the spot.

**The `accelerate` find (CH010):** `MegatronEngine.get_module_config`
builds one callback per model chunk for distributed-training parameter
sync: `[lambda x: self.optimizer.finish_param_sync(model_index, x) for
model_index in range(len(self.module))]`. Every lambda captures
`model_index` by reference; by the time any of them actually runs, the
comprehension has finished and `model_index` holds its final value for
*all* of them - whichever chunk's callback fires, it reports the
*last* chunk's index. Fixed with the standard default-argument capture
(`model_index=model_index`) and a regression test that fails on the
pre-fix code (all three callbacks report index 2) and passes on the fix.
PR: [huggingface/accelerate#4273](https://github.com/huggingface/accelerate/pull/4273).

Scanning ~20 major Python AI/ML frameworks with the fixed CH007/CH008/CH009
turned up zero further real instances beyond the ones above - itself a
result, not a null: CH008's bug fails immediately and unconditionally, so
it's very unlikely to survive basic testing; CH007 and CH009 both only
match same-file names by design, and most real cases of either are
plausibly cross-module.

**The optuna, llama_index, and litellm finds (CH011):** all three are
`@lru_cache(maxsize=None)` (or a fixed `maxsize`) decorating an instance
method - a strong reference to `self` retained for the life of the
process. In optuna, `_FanovaTree`'s node-lookup methods leak every tree
built for a `get_param_importances()` call (one per random-forest
estimator). In llama_index, `VectaraIndex._get_corpus_key` leaks the
index itself - and since `VectaraIndex.__del__` exists specifically to
close the index's `requests.Session` on garbage collection, the leak
silently disables that cleanup too, so an HTTP session leaks along with
every index. In litellm, `Router._cached_get_model_group_info` leaks
every `Router` that's ever served a request through it - proved this
survives even a correctly-called `router.discard()` (Router's own
documented cleanup method), so it isn't a "you forgot to clean up" bug.
All three fixed the same way: move the cache from a class-level decorator
to a per-instance one built in `__init__`, so it's freed with the
instance instead of outliving it - the exact pattern litellm's own
`cached_deployment_model_info` sibling method already used, just not yet
applied to this one. Each has a regression test verified to fail pre-fix
and pass post-fix.
PRs: [optuna/optuna#6859](https://github.com/optuna/optuna/pull/6859),
[run-llama/llama_index#23089](https://github.com/run-llama/llama_index/pull/23089),
[BerriAI/litellm#41582](https://github.com/BerriAI/litellm/pull/41582).

**A third CH011 shape needed a guard instead of a PR:** dspy's `Image` (a
pydantic model) caches `format()` the same way, but `Image` is frozen
(`model_config = ConfigDict(frozen=True)`), which makes it hashable and
equal *by field value*, not identity. Checked directly rather than
assumed: two separately constructed instances with equal fields hash
equal, and the second one's call is served from the first's cache entry
without ever being inserted itself — bounded, value-based memoization,
not a leak. CH011 now recognizes a frozen `@dataclass` or a frozen
pydantic model and skips it.

**CH016 found and fixed its own false positive the day it shipped.** The
first real-corpus scan of `unclosed-socket` turned up three hits in
vllm's distributed process-group rendezvous code - all three sockets were
actually handed off correctly (returned inside a tuple, collected into a
list that's itself returned, passed as an argument into a function that
takes ownership), just not in a shape CH005 (the check this one was
modeled on) ever needed to recognize, since files aren't handed off this
way nearly as often as rendezvous sockets are. Fixed by treating a name
as escaped when it's returned as part of a tuple/list or passed as an
argument to any call. A full corpus rescan afterward found zero remaining
CH016 hits.

**CH021 did the same thing twice, minutes apart.** The first real-corpus
scan found a false positive in vllm - `from .chunk import
chunk_gated_delta_rule`, a relative import of vllm's own local `chunk.py`
sibling module, not the removed stdlib `chunk`. `ast.ImportFrom.module`
is `"chunk"` either way; only `node.level` (the leading-dot count) tells
a relative import apart from an absolute one, and the check wasn't
checking it. Fixed, rescanned, and found a *second* false positive in
agno: `try: import imghdr except ImportError: import filetype` - a
real, deliberate fallback that already anticipates this exact removal,
not a bug waiting to happen. Added a second guard: skip an import inside
a `try:` body whose `except` catches `ImportError` (or anything
broader). A full corpus rescan after both fixes found zero remaining
CH021 hits.

**CH026 found four real, previously-unreported bugs on its first real
scan.** All four are the exact same shape: a class-level mutable default
(`items = []`) mutated in place via `self.items.append(...)` (or
subscript assignment) with no per-instance reassignment anywhere, so
every instance of the class shares and corrupts the *same* object. In
vllm's `AXK1ForCausalLM`, `self.packed_modules_mapping["qkv_proj"] =
[...]` patches a routing table shared by every instance of the model
class. In llama_index's `ZapierToolSpec`, `self.spec_functions.append(...)`
means a second tool-spec instance (a different API key, a different
user) inherits every action name the first instance ever registered. In
optuna's CLI `_Studies` command, `self._study_list_header.append(...)`
does the same to a table-header list. In HuggingFace transformers'
`CodeGenTokenizer`, `self.model_input_names.append("token_type_ids")`
means constructing one tokenizer with `return_token_type_ids=True`
silently changes what field every *other* `CodeGenTokenizer` instance in
the same process expects, regardless of how it was configured - exactly
the "spooky action at a distance" class of bug this project exists to
catch. None have PRs yet: vllm and transformers both require AI-assisted
PRs to carry an explicit disclosure, which this project's own policy
doesn't do, so those two are documented here rather than filed.

**CH028 hit the exact same name-collision problem CH018/CH022 already
had a guard for, because that guard didn't get reused.** The very first
corpus scan came back with ~30 hits, almost all in agno - which doesn't
use `threading.Timer` at all. `from agno.utils.timer import Timer` is
agno's own unrelated stopwatch class, called as `Timer()` with zero
arguments (real `threading.Timer` requires `interval` and `function` and
would raise `TypeError` immediately). Fixed by requiring `from threading
import Timer` before trusting a bare `Timer(...)` call - the same guard
already built for CH022's `coroutine` minutes earlier in the same
session, just not applied here the first time. Also missed CH009's
`daemon=True` escape entirely (found in weaviate-python-client's
watchdog timer, `_timeout_timer.daemon = True`, a deliberate
"outlive the caller" choice) - added both a constructor-kwarg and a
post-construction-assignment check for it, matching CH009 exactly. Real
hits remain in marimo (a non-daemon browser-opening timer, never
cancelled) and transformers (a chained, never-captured checkpoint-retry
timer).

**CH025 and CH027 each found one real bug in the first scan, and one
real gap in the check.** CH025 (is-literal-comparison) flagged litellm's
`if "usage" in response_obj is not None:` - but for the wrong reason.
`ast.Compare` puts every operand and every op from a chained comparison
in one node; checking "is there a literal anywhere" and "is there an
`is`/`is not` anywhere" independently, without pairing each op with its
own adjacent operands, matched the string literal (paired with `in`)
against the wrong op (`is not`, actually comparing `response_obj` to the
allowed singleton `None`). Fixed by walking the chain as adjacent
`(left, op, right)` triples. CH027 (unwaited-subprocess) flagged dspy's
`process = subprocess.Popen(...)`, followed by `lm.process = process` -
a real hand-off to a different object, reaped later through a separate
`terminate_process(lm.process)` call, the same "stored as any object's
attribute" escape CH009/CH016/CH028 already needed. Added it.

**CH029 found a real bug in letta on day one, and its own precision gap
right after.** The first corpus scan flagged `except Exception as e:
result["error"] = str(e)` followed by `finally: return result` in
letta's job-callback dispatcher - but that except deliberately never
re-raises (the code comment says so directly: "callback failures should
not affect job completion"), so nothing is actually pending to swallow
by the time `finally` runs. Fixed by skipping a `try` whose `except`
clauses never re-raise anywhere in their own scope - there's nothing
live left to discard at that point. The same scan also turned up a
*more serious*, still-real instance in two of letta's LLM streaming
adapters: `except BaseException: <log, then re-raise a typed error>`
immediately followed by `finally: if not stream_started: return` -
except `stream_started` is unconditionally set `True` a few lines
earlier with no other assignment anywhere in the function, so today
that specific `return` is dead code, not a currently-live swallow. Read
carefully rather than assumed, and not filed as a bug report since it
isn't actually firing right now - but flagged as exactly the kind of
fragile code a future refactor could silently turn into a real one.

**Two checks we built and did not ship.** `exception-chaining` (`except X
as e: raise Y(...)` with no `from e`, discarding the real traceback -
overlaps flake8-bugbear B904) worked exactly as designed, but at a scale
that says more about how common the pattern is than about anything worth
flagging: **1,911 hits across the same ~20-framework corpus**. Shipping a
check that fires that often would make every scan result mostly noise,
undermining the "a finding must be defensible" standard the rest of this
tool holds itself to.

`cancelled-error-swallowed` (`except asyncio.CancelledError: pass` -
premise: silently swallowing task cancellation is a bug) went further
than volume alone: the **first two real hits checked**, in two different
frameworks, were both correct code, not bugs. agno's was `existing_task.
cancel(); try: await existing_task; except CancelledError: pass` - the
textbook-correct way to await a task's own cancellation. letta's was an
explicit, logged recovery path (`except (CancelledError, ...) as e: logger
.info(...); <continue processing>`) with a comment literally saying it was
overriding the cancellation on purpose. Unlike the exception-chaining
volume problem, this one meant the check's core premise was false in a
large fraction of real occurrences - so it was deleted outright rather
than kept at a lower confidence tier. Both are: built, measured, and
deliberately left out - a real decision, not an oversight.
