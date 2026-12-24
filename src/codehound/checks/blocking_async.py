"""CH001 - Blocking call inside an async function.

A synchronous, blocking call (``time.sleep``, ``requests.get`` ...) executed
directly inside an ``async def`` freezes the *entire* event loop: every other
coroutine, task and the agent loop itself stalls for the duration of the call.
The fix is the async equivalent (``await asyncio.sleep``, ``httpx.AsyncClient``,
``loop.run_in_executor`` ...).

The same goes for a synchronous SDK client: ``client.chat.completions.create()``
on an ``openai.OpenAI`` holds up every other request the server is handling
until the model has answered. Those calls look identical to the async ones, so
they're only flagged when this file shows the client being created as a
synchronous one (see ``sync_clients.py`` for the supported SDKs).

Real-world: this is exactly the bug fixed in agno's Couchbase vector store,
where ``time.sleep(1)`` sat inside ``_async_create_collection_and_scope``.
"""

from __future__ import annotations

import ast

from codehound.core import (
    Check,
    Finding,
    attr_call_parts,
    is_awaited,
    running_async_function,
    walk,
)
from codehound.sync_clients import SyncClients

# (module, attribute) pairs that block the calling thread.
_BLOCKING_CALLS = {
    ("time", "sleep"),
    ("requests", "get"),
    ("requests", "post"),
    ("requests", "put"),
    ("requests", "delete"),
    ("requests", "patch"),
    ("requests", "head"),
    ("requests", "request"),
    ("subprocess", "run"),
    ("subprocess", "call"),
    ("subprocess", "check_call"),
    ("subprocess", "check_output"),
    ("os", "system"),
    ("urllib.request", "urlopen"),
}


class BlockingCallInAsync(Check):
    code = "CH001"
    name = "blocking-call-in-async"
    description = "Synchronous blocking call inside an async function freezes the event loop."

    def run(self, tree: ast.AST, parents: dict, path: str) -> list[Finding]:
        findings: list[Finding] = []
        clients: SyncClients | None = None
        for node in walk(tree):
            # An awaited call (e.g. `await client.post(...)`) does not block the
            # event loop, even if the receiver name collides with a sync library.
            if not isinstance(node, ast.Call) or is_awaited(node, parents):
                continue
            fn = running_async_function(node, parents)
            if fn is None:
                continue

            called, fix = None, "the async equivalent"
            if attr_call_parts(node) in _BLOCKING_CALLS:
                called = "{}.{}()".format(*attr_call_parts(node))
            else:
                clients = clients or SyncClients(tree, parents)
                origin = clients.origin(node.func)  # `from time import sleep`
                if origin and tuple(origin.rsplit(".", 1)) in _BLOCKING_CALLS:
                    called = f"{origin}()"
                else:
                    blocking = clients.blocking_call(node)
                    if blocking:
                        called, fix = blocking[0], f"`{blocking[1]}`"
            if called is None:
                continue
            findings.append(
                Finding(
                    path=path,
                    line=node.lineno,
                    col=node.col_offset,
                    code=self.code,
                    message=(
                        f"`{called}` blocks the event loop inside "
                        f"async function `{fn.name}`; use {fix}."
                    ),
                )
            )
        return findings
