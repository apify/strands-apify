"""`ApifyTools` and `ApifyToolsAsync`: the Apify tools with an explicit token, one shared client and own settings."""

import asyncio
import functools
import inspect
import threading
from abc import abstractmethod
from collections.abc import Sequence
from decimal import Decimal
from types import TracebackType
from typing import Any, Generic, Self, TypeVar

from strands import tool
from strands.tools import ToolProvider
from strands.tools.decorator import DecoratedFunctionTool
from strands.types.tools import AgentTool

from ._core import _ASYNC_TOOL_IMPLS as _CORE_ASYNC_TOOL_IMPLS
from ._core import APIFY_CORE_TOOLS
from ._search_crawling import _ASYNC_TOOL_IMPLS as _SEARCH_ASYNC_TOOL_IMPLS
from ._search_crawling import APIFY_SEARCH_TOOLS
from ._social_media import _ASYNC_TOOL_IMPLS as _SOCIAL_ASYNC_TOOL_IMPLS
from ._social_media import APIFY_SOCIAL_TOOLS
from ._utils import (
    ApifyToolClient,
    _ApifyToolClientAsync,
    _check_dependency,
    _error_result,
    _optional_charge_limit,
    _resolve_token,
    _tool_context,
    _ToolContext,
)

_ModuleTool = DecoratedFunctionTool[..., dict[str, Any]]
# A tool of an `ApifyTools` or `ApifyToolsAsync` instance. Callable directly, like the module-level tools.
_BoundTool = DecoratedFunctionTool[..., Any]
_ClientT = TypeVar('_ClientT', ApifyToolClient, _ApifyToolClientAsync)

_PRESETS: dict[str, Sequence[_ModuleTool]] = {
    'core': APIFY_CORE_TOOLS,
    'search': APIFY_SEARCH_TOOLS,
    'social': APIFY_SOCIAL_TOOLS,
    'all': [*APIFY_CORE_TOOLS, *APIFY_SOCIAL_TOOLS, *APIFY_SEARCH_TOOLS],
}

_ASYNC_TOOL_IMPLS = {**_CORE_ASYNC_TOOL_IMPLS, **_SOCIAL_ASYNC_TOOL_IMPLS, **_SEARCH_ASYNC_TOOL_IMPLS}


def _select_tools(tools: str | Sequence[str | AgentTool]) -> list[_ModuleTool]:
    """Return the module-level tools named by a preset, or by a list of tool names or tools."""
    if isinstance(tools, str):
        if tools not in _PRESETS:
            raise ValueError(
                f'Unknown tools preset {tools!r}. Use one of {", ".join(_PRESETS)} or a list of tool names.'
            )
        return list(_PRESETS[tools])
    by_name = {t.tool_name: t for t in _PRESETS['all']}
    names: list[str] = [t if isinstance(t, str) else getattr(t, 'tool_name', repr(t)) for t in tools]
    unknown = [name for name in names if name not in by_name]
    if unknown:
        raise ValueError(f'Unknown tools: {", ".join(unknown)}. Known tools: {", ".join(by_name)}.')
    if not names:
        raise ValueError('tools must name at least one tool.')
    return [by_name[name] for name in names]


class _ApifyToolsBase(ToolProvider, Generic[_ClientT]):
    """What `ApifyTools` and `ApifyToolsAsync` share: the settings, the tool list and the agents that use them."""

    def __init__(
        self,
        apify_token: str | None,
        *,
        max_total_charge_usd: Decimal | float | str | None,
        mark_output_untrusted: bool | None,
    ) -> None:
        _check_dependency()
        # Resolved once, so a client reopened for a later agent doesn't read the environment again.
        self._token = _resolve_token(apify_token)
        self._max_total_charge_usd = _optional_charge_limit(max_total_charge_usd)
        self._mark_output_untrusted = mark_output_untrusted
        self._tools: list[_BoundTool] = []
        self._consumers: set[Any] = set()
        # Agents register and are cleaned up on different threads, e.g. an agent per request in a threaded server, so
        # the consumer set and the open or closed client change together under this lock.
        self._lock = threading.Lock()
        self._open()

    @abstractmethod
    def _new_client(self) -> _ClientT:
        """Create a client with this instance's token and charge limit."""

    def _open(self) -> None:
        """Create the shared client and the context the tools run with."""
        self._client = self._new_client()
        self._context = _ToolContext(client=self._client, mark_output_untrusted=self._mark_output_untrusted)
        self._closed = False

    @property
    def tools(self) -> list[_BoundTool]:
        """The selected tools, bound to this instance's client and settings."""
        return list(self._tools)

    async def load_tools(self, **kwargs: Any) -> Sequence[AgentTool]:  # noqa: ARG002
        """Return the selected tools. Called by the agent when it registers this provider."""
        return self.tools

    def add_consumer(self, consumer_id: Any, **kwargs: Any) -> None:  # noqa: ARG002
        """Register an agent that uses the tools, and open a new shared client if the previous one was closed.

        An agent closes the client when it is cleaned up or garbage collected, so an instance shared by agents that
        come and go, such as one agent per request, needs a new client for the next agent.
        """
        with self._lock:
            if self._closed:
                self._open()
            self._consumers.add(consumer_id)

    def remove_consumer(self, consumer_id: Any, **kwargs: Any) -> None:  # noqa: ARG002
        """Unregister an agent, and close the shared client when no agent uses the tools any more."""
        with self._lock:
            self._consumers.discard(consumer_id)
            client = None if self._consumers else self._detach()
        if client is not None:
            self._close_client(client)

    def close(self) -> None:
        """Close the shared client. Calling it again does nothing."""
        with self._lock:
            client = self._detach()
        if client is not None:
            self._close_client(client)

    def _detach(self) -> _ClientT | None:
        """Mark the instance closed and return the client to close, or `None` if it is already closed.

        Call it with the lock held. The client is closed after the lock is released, so a slow close doesn't block an
        agent that registers meanwhile; that agent gets a new client.
        """
        if self._closed:
            return None
        self._closed = True
        return self._client

    @abstractmethod
    def _close_client(self, client: _ClientT) -> None:
        """Close a client that `_detach` returned."""


class ApifyTools(_ApifyToolsBase[ApifyToolClient]):
    """The Apify tools for a Strands agent, with an explicit token, one shared client and their own settings.

    Pass the instance to `Agent(tools=[...])`. The tools have the same names, parameters and descriptions as the
    module-level tools. The agent closes the shared client on `agent.cleanup()`, and an agent that registers later gets
    a new one, so one instance can serve agents that come and go. Outside an agent, use the instance as a context
    manager or call `close()`.

    Args:
        apify_token: Apify API token. Defaults to the `APIFY_TOKEN` environment variable.
        tools: A preset (`'core'`, `'search'`, `'social'` or `'all'`), or a list of tool names or tools such as
            `APIFY_SEARCH_TOOLS`. Defaults to `'core'`.
        max_total_charge_usd: Maximum cost in USD of each Actor or task run. Defaults to the
            `STRANDS_APIFY_MAX_TOTAL_CHARGE_USD` environment variable.
        mark_output_untrusted: Whether to wrap third-party content in untrusted content markers. Defaults to the
            `STRANDS_APIFY_MARK_OUTPUT_UNTRUSTED` environment variable, which leaves them on unless set to `0`.

    Raises:
        ValueError: When there is no token, `tools` names an unknown preset or tool, or `max_total_charge_usd` is
            not a positive number.
    """

    def __init__(
        self,
        apify_token: str | None = None,
        *,
        tools: str | Sequence[str | AgentTool] = 'core',
        max_total_charge_usd: Decimal | float | str | None = None,
        mark_output_untrusted: bool | None = None,
    ) -> None:
        selected = _select_tools(tools)
        super().__init__(
            apify_token, max_total_charge_usd=max_total_charge_usd, mark_output_untrusted=mark_output_untrusted
        )
        self._tools = [self._with_context(module_tool) for module_tool in selected]

    def _new_client(self) -> ApifyToolClient:
        return ApifyToolClient(self._token, max_total_charge_usd=self._max_total_charge_usd)

    def _with_context(self, module_tool: _ModuleTool) -> _BoundTool:
        """Return a copy of a module-level tool that runs with this instance's client and settings."""
        func = inspect.unwrap(module_tool)

        # `functools.wraps` keeps the name, signature and docstring, so Strands builds the same tool spec.
        @functools.wraps(func)
        def run_with_context(*args: Any, **kwargs: Any) -> Any:
            token = _tool_context.set(self._context)
            try:
                return func(*args, **kwargs)
            finally:
                _tool_context.reset(token)

        return tool(run_with_context)

    def _close_client(self, client: ApifyToolClient) -> None:
        client.client.http_client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


class ApifyToolsAsync(_ApifyToolsBase[_ApifyToolClientAsync]):
    """`ApifyTools` with `async` tools on `ApifyClientAsync`, so a long Actor run doesn't hold a worker thread.

    The tools have the same names, parameters, descriptions and results as in `ApifyTools`. Calling one directly
    returns a coroutine. The agent closes the shared client on `agent.cleanup()`, and an agent that registers later
    gets a new one. Outside an agent, use the instance as an async context manager or call `aclose()`.

    Args:
        apify_token: Apify API token. Defaults to the `APIFY_TOKEN` environment variable.
        tools: A preset (`'core'`, `'search'`, `'social'` or `'all'`), or a list of tool names or tools such as
            `APIFY_SEARCH_TOOLS`. Defaults to `'core'`.
        max_total_charge_usd: Maximum cost in USD of each Actor or task run. Defaults to the
            `STRANDS_APIFY_MAX_TOTAL_CHARGE_USD` environment variable.
        mark_output_untrusted: Whether to wrap third-party content in untrusted content markers. Defaults to the
            `STRANDS_APIFY_MARK_OUTPUT_UNTRUSTED` environment variable, which leaves them on unless set to `0`.

    Raises:
        ValueError: When there is no token, `tools` names an unknown preset or tool, or `max_total_charge_usd` is
            not a positive number.
    """

    def __init__(
        self,
        apify_token: str | None = None,
        *,
        tools: str | Sequence[str | AgentTool] = 'core',
        max_total_charge_usd: Decimal | float | str | None = None,
        mark_output_untrusted: bool | None = None,
    ) -> None:
        selected = _select_tools(tools)
        self._close_task: asyncio.Task[None] | None = None
        super().__init__(
            apify_token, max_total_charge_usd=max_total_charge_usd, mark_output_untrusted=mark_output_untrusted
        )
        self._tools = [self._async_twin(module_tool) for module_tool in selected]

    def _new_client(self) -> _ApifyToolClientAsync:
        return _ApifyToolClientAsync(self._token, max_total_charge_usd=self._max_total_charge_usd)

    def _async_twin(self, module_tool: _ModuleTool) -> _BoundTool:
        """Return the async twin of a module-level tool, running with this instance's client and settings."""
        func = inspect.unwrap(module_tool)
        name = func.__name__
        impl = _ASYNC_TOOL_IMPLS[name]
        signature = inspect.signature(func)

        # `functools.wraps` keeps the name, signature and docstring, so Strands builds the same tool spec.
        @functools.wraps(func)
        async def run_async(*args: Any, **kwargs: Any) -> dict[str, Any]:
            arguments = signature.bind(*args, **kwargs)
            arguments.apply_defaults()
            token = _tool_context.set(self._context)
            try:
                return await impl(self._client, arguments.arguments)
            except Exception as e:
                return _error_result(e, name)
            finally:
                _tool_context.reset(token)

        return tool(run_async)

    async def aclose(self) -> None:
        """Close the shared client. Calling it again does nothing."""
        with self._lock:
            client = self._detach()
        if client is not None:
            await client.client.http_client.aclose()

    def close(self) -> None:
        """Close the shared client from sync code, as `agent.cleanup()` does.

        Inside a running event loop, the close is scheduled on that loop and may not finish before the loop ends;
        otherwise it runs to completion here in a new event loop. In async code, use `await aclose()` instead.
        """
        super().close()

    def _close_client(self, client: _ApifyToolClientAsync) -> None:
        # Bound to the detached client, so a scheduled close doesn't touch a client opened for a later agent.
        closing = client.client.http_client.aclose()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(closing)
        else:
            self._close_task = loop.create_task(closing)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()
