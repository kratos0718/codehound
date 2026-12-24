"""Recognize blocking calls made through a synchronous SDK client.

``client.chat.completions.create()`` blocks the event loop if ``client`` is an
``openai.OpenAI`` and is fine if it's an ``AsyncOpenAI``. The call looks the
same either way, so this traces the client back to where the file creates it,
and only answers when every assignment to that name is a known synchronous
client. A parameter, a conditional, or a wrapped client is left alone.
"""

from __future__ import annotations

import ast
from typing import Iterator, NamedTuple

from codehound.core import walk

_HTTP = frozenset({"get", "options", "head", "post", "put", "patch", "delete", "request"})
_OPENAI = frozenset(
    {
        "audio.speech.create",
        "audio.transcriptions.create",
        "audio.translations.create",
        "beta.chat.completions.parse",
        "chat.completions.create",
        "chat.completions.parse",
        "completions.create",
        "embeddings.create",
        "files.content",
        "files.create",
        "files.delete",
        "files.retrieve",
        "images.edit",
        "images.generate",
        "moderations.create",
        "responses.create",
        "responses.parse",
        "responses.retrieve",
    }
)
_ANTHROPIC = frozenset(
    {
        "beta.messages.count_tokens",
        "beta.messages.create",
        "messages.batches.create",
        "messages.batches.retrieve",
        "messages.count_tokens",
        "messages.create",
    }
)
_COHERE = frozenset({"chat", "embed", "rerank"})
_OLLAMA = frozenset(
    {"chat", "create", "delete", "embed", "embeddings", "generate", "list", "ps", "pull", "show"}
)


class SyncClient(NamedTuple):
    name: str  # e.g. "openai.OpenAI"
    replacement: str
    methods: frozenset  # attribute paths that do network I/O before returning


# Each method here is a coroutine on the SDK's async client, i.e. it does I/O.
# Ones that return a lazy iterator or context manager are left out.
_CLIENTS = {
    c.name: c
    for c in (
        SyncClient("openai.OpenAI", "AsyncOpenAI", _OPENAI),
        SyncClient("openai.AzureOpenAI", "AsyncAzureOpenAI", _OPENAI),
        SyncClient("anthropic.Anthropic", "AsyncAnthropic", _ANTHROPIC),
        SyncClient("anthropic.AnthropicBedrock", "AsyncAnthropicBedrock", _ANTHROPIC),
        SyncClient("anthropic.AnthropicVertex", "AsyncAnthropicVertex", _ANTHROPIC),
        SyncClient(
            "groq.Groq",
            "AsyncGroq",
            frozenset(
                {
                    "audio.transcriptions.create",
                    "audio.translations.create",
                    "chat.completions.create",
                    "embeddings.create",
                }
            ),
        ),
        SyncClient(
            "together.Together",
            "AsyncTogether",
            frozenset(
                {
                    "chat.completions.create",
                    "completions.create",
                    "embeddings.create",
                    "images.generate",
                }
            ),
        ),
        SyncClient("cohere.Client", "AsyncClient", _COHERE),
        SyncClient("cohere.ClientV2", "AsyncClientV2", _COHERE),
        SyncClient(
            "huggingface_hub.InferenceClient",
            "AsyncInferenceClient",
            frozenset(
                {
                    "automatic_speech_recognition",
                    "chat.completions.create",
                    "chat_completion",
                    "feature_extraction",
                    "image_to_text",
                    "sentence_similarity",
                    "summarization",
                    "text_classification",
                    "text_generation",
                    "text_to_image",
                    "text_to_speech",
                    "token_classification",
                    "translation",
                }
            ),
        ),
        SyncClient("ollama.Client", "AsyncClient", _OLLAMA),
        SyncClient(
            "tavily.TavilyClient",
            "AsyncTavilyClient",
            frozenset({"crawl", "extract", "get_search_context", "map", "qna_search", "search"}),
        ),
        SyncClient("httpx.Client", "httpx.AsyncClient", _HTTP | {"send"}),
        SyncClient("httpx2.Client", "httpx2.AsyncClient", _HTTP | {"send"}),
        SyncClient("requests.Session", "httpx.AsyncClient", _HTTP | {"send"}),
        SyncClient("requests.session", "httpx.AsyncClient", _HTTP | {"send"}),
    )
}

# Module-level functions that block, by the full name they're imported from.
_FUNCTIONS = {
    **{f"httpx.{m}": "httpx.AsyncClient" for m in _HTTP},
    **{f"httpx2.{m}": "httpx2.AsyncClient" for m in _HTTP},
    **{f"ollama.{m}": "ollama.AsyncClient" for m in _OLLAMA},
}

_FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _dotted(node: ast.expr) -> tuple[ast.expr, list[str]]:
    """``a.b.c`` -> ``(<Name a>, ["b", "c"])``; the root can be any expression."""
    attrs: list[str] = []
    while isinstance(node, ast.Attribute):
        attrs.append(node.attr)
        node = node.value
    return node, attrs[::-1]


def _is_none(value: ast.expr | None) -> bool:
    """Is it a literal ``None``? (A Python ``None`` here means "unknown".)"""
    return isinstance(value, ast.Constant) and value.value is None


def _is_lazy_stream(name: str, call: ast.Call) -> bool:
    """Does ``call`` only return a generator? With ``stream=True`` ollama sends
    the request on the first iteration; the other SDKs send it right away."""
    return name.startswith("ollama.") and any(
        kw.arg in ("stream", None)  # None is `**kwargs`
        and not (isinstance(kw.value, ast.Constant) and kw.value.value is False)
        for kw in call.keywords
    )


def _own_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """Nodes that run in ``scope`` itself, not in a function or class nested in it."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (*_FUNCTION_NODES, ast.ClassDef)):
            stack.extend(ast.iter_child_nodes(node))


def _assignments(nodes) -> Iterator[tuple[ast.expr, ast.expr]]:
    """``(target, value)`` for each statement that gives one target one value."""
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                yield target, node.value
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
            if node.value is not None:
                yield node.target, node.value
        elif isinstance(node, ast.With):
            for item in node.items:
                if item.optional_vars is not None:
                    yield item.optional_vars, item.context_expr


class SyncClients:
    """Answers ``blocking_call(call)`` for one parsed file."""

    def __init__(self, tree: ast.AST, parents: dict) -> None:
        self._tree = tree
        self._parents = parents
        self._imports: dict[str, str | None] = {}
        self._scopes: dict[int, dict[str, list[ast.expr | None]]] = {}
        for node in walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self._add_import(alias.asname or top, alias.name if alias.asname else top)
            elif isinstance(node, ast.ImportFrom):
                module = "." * node.level + (node.module or "")
                for alias in node.names:
                    self._add_import(alias.asname or alias.name, f"{module}.{alias.name}")

    def _add_import(self, name: str, origin: str) -> None:
        # One name imported from two places could be either of them.
        self._imports[name] = origin if self._imports.get(name, origin) == origin else None

    def blocking_call(self, call: ast.Call) -> tuple[str, str] | None:
        """``(description, async replacement)`` if ``call`` blocks, else None."""
        root, attrs = _dotted(call.func)

        origin = self.origin(call.func)
        if origin in _FUNCTIONS and not _is_lazy_stream(origin, call):
            return f"{origin}()", _FUNCTIONS[origin]

        if isinstance(root, ast.Call):  # OpenAI().chat.completions.create()
            client = self._constructed(root)
        elif isinstance(root, ast.Name) and root.id == "self" and len(attrs) > 1:
            client = self._client_of(self._self_attribute(call, attrs.pop(0)))
        elif isinstance(root, ast.Name):
            client = self._client_of(self._variable(call, root.id))
        else:
            return None
        if client is None or ".".join(attrs) not in client.methods:
            return None
        if _is_lazy_stream(client.name, call):
            return None
        return f"{client.name}().{'.'.join(attrs)}()", client.replacement

    def origin(self, node: ast.expr) -> str | None:
        """The imported thing ``node`` refers to, e.g. ``"openai.OpenAI"``."""
        root, attrs = _dotted(node)
        if not isinstance(root, ast.Name) or not self._imports.get(root.id):
            return None
        if any(not _is_none(v) for v in self._variable(node, root.id)):
            return None  # shadowed by a parameter or another assignment
        return ".".join([self._imports[root.id], *attrs])

    def _constructed(self, value: ast.expr | None) -> SyncClient | None:
        if not isinstance(value, ast.Call):
            return None
        return _CLIENTS.get(self.origin(value.func) or "")

    def _client_of(self, values: list[ast.expr | None]) -> SyncClient | None:
        """The one sync client all of ``values`` create. A ``None`` placeholder
        doesn't count, since nothing can be called on it."""
        clients = {self._constructed(v) for v in values if not _is_none(v)}
        return clients.pop() if len(clients) == 1 else None

    def _variable(self, node: ast.AST, name: str) -> list[ast.expr | None]:
        """Every value bound to ``name`` in the innermost scope that binds it;
        ``None`` stands for one that can't be known (a parameter, a loop)."""
        cur = self._parents.get(id(node))
        while cur is not None:
            if isinstance(cur, (*_FUNCTION_NODES, ast.Module)):
                values = self._bindings(cur).get(name)
                if values:
                    return values
            cur = self._parents.get(id(cur))
        return []

    def _bindings(self, scope: ast.AST) -> dict[str, list[ast.expr | None]]:
        if id(scope) in self._scopes:
            return self._scopes[id(scope)]
        found: dict[str, list[ast.expr | None]] = {}
        nodes = list(_own_nodes(scope))
        shared = {n for node in nodes if isinstance(node, ast.Global) for n in node.names}
        if isinstance(scope, ast.Module):
            # `global client; client = OpenAI()` in a function binds it here.
            for fn in ast.walk(scope):
                if isinstance(fn, _FUNCTION_NODES[:2]):
                    own = list(_own_nodes(fn))
                    names = {n for node in own if isinstance(node, ast.Global) for n in node.names}
                    if names:
                        self._collect(own, found, only=names)
        else:
            args = scope.args
            for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg):
                if arg is not None:
                    found.setdefault(arg.arg, []).append(None)
        self._collect(nodes, found, skip=shared)
        self._scopes[id(scope)] = found
        return found

    @staticmethod
    def _collect(nodes, found, only=None, skip=frozenset()) -> None:
        known = {
            id(target): value
            for target, value in _assignments(nodes)
            if isinstance(target, ast.Name)
        }
        for node in nodes:
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                name, value = node.id, known.get(id(node))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name, value = node.name, None
            elif isinstance(node, ast.ExceptHandler) and node.name:
                name, value = node.name, None
            else:
                continue
            if name not in skip and (only is None or name in only):
                found.setdefault(name, []).append(value)

    def _self_attribute(self, node: ast.AST, attr: str) -> list[ast.expr | None]:
        """Every value the enclosing class gives ``self.<attr>``."""
        cls = self._parents.get(id(node))
        while cls is not None and not isinstance(cls, ast.ClassDef):
            cls = self._parents.get(id(cls))
        if cls is None:
            return []
        values = list(self._bindings_of_class(cls).get(attr, []))
        nodes = list(ast.walk(cls))
        known = {id(target): value for target, value in _assignments(nodes)}
        for n in nodes:
            if (
                isinstance(n, ast.Attribute)
                and isinstance(n.ctx, ast.Store)
                and n.attr == attr
                and isinstance(n.value, ast.Name)
                and n.value.id == "self"
            ):
                values.append(known.get(id(n)))
        return values

    def _bindings_of_class(self, cls: ast.ClassDef) -> dict[str, list[ast.expr | None]]:
        found: dict[str, list[ast.expr | None]] = {}
        self._collect(list(_own_nodes(cls)), found)
        return found
