"""`ApifyTools`: the Apify tools with an explicit token, one shared client and per-instance settings."""

import functools
import inspect
from collections.abc import Sequence
from decimal import Decimal
from types import TracebackType
from typing import Any, Self

from strands import tool
from strands.tools import ToolProvider
from strands.tools.decorator import DecoratedFunctionTool
from strands.types.tools import AgentTool

from ._core import APIFY_CORE_TOOLS
from ._search_crawling import APIFY_SEARCH_TOOLS
from ._social_media import APIFY_SOCIAL_TOOLS
from ._utils import ApifyToolClient, _tool_context, _ToolContext

_ModuleTool = DecoratedFunctionTool[..., dict[str, Any]]

_PRESETS: dict[str, Sequence[_ModuleTool]] = {
    'core': APIFY_CORE_TOOLS,
    'search': APIFY_SEARCH_TOOLS,
    'social': APIFY_SOCIAL_TOOLS,
    'all': [*APIFY_CORE_TOOLS, *APIFY_SOCIAL_TOOLS, *APIFY_SEARCH_TOOLS],
}


def _select_tools(tools: str | Sequence[str]) -> list[_ModuleTool]:
    """Return the module-level tools named by a preset or a list of tool names."""
    if isinstance(tools, str):
        if tools not in _PRESETS:
            raise ValueError(
                f'Unknown tools preset {tools!r}. Use one of {", ".join(_PRESETS)} or a list of tool names.'
            )
        return list(_PRESETS[tools])
    by_name = {t.tool_name: t for t in _PRESETS['all']}
    unknown = [name for name in tools if name not in by_name]
    if unknown:
        raise ValueError(f'Unknown tools: {", ".join(unknown)}. Known tools: {", ".join(by_name)}.')
    if not tools:
        raise ValueError('tools must name at least one tool.')
    return [by_name[name] for name in tools]


class ApifyTools(ToolProvider):
    """The Apify tools for a Strands agent, with an explicit token, one shared client and their own settings.

    Pass the instance to `Agent(tools=[...])`. The tools have the same names, parameters and descriptions as the
    module-level tools. The agent closes the shared client on `agent.cleanup()`; outside an agent, use the instance
    as a context manager or call `close()`.

    Args:
        apify_token: Apify API token. Defaults to the `APIFY_TOKEN` environment variable.
        tools: A preset (`'core'`, `'search'`, `'social'` or `'all'`) or a list of tool names. Defaults to `'core'`.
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
        tools: str | Sequence[str] = 'core',
        max_total_charge_usd: Decimal | float | str | None = None,
        mark_output_untrusted: bool | None = None,
    ) -> None:
        selected = _select_tools(tools)
        client = ApifyToolClient(apify_token, max_total_charge_usd=max_total_charge_usd)
        self._context = _ToolContext(client=client, mark_output_untrusted=mark_output_untrusted)
        self._tools = [self._with_context(module_tool) for module_tool in selected]
        self._consumers: set[Any] = set()
        self._closed = False

    @property
    def tools(self) -> list[AgentTool]:
        """The selected tools, bound to this instance's client and settings."""
        return list(self._tools)

    def _with_context(self, module_tool: _ModuleTool) -> AgentTool:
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

    async def load_tools(self, **kwargs: Any) -> Sequence[AgentTool]:  # noqa: ARG002
        """Return the selected tools. Called by the agent when it registers this provider."""
        return self.tools

    def add_consumer(self, consumer_id: Any, **kwargs: Any) -> None:  # noqa: ARG002
        """Register an agent that uses the tools."""
        self._consumers.add(consumer_id)

    def remove_consumer(self, consumer_id: Any, **kwargs: Any) -> None:  # noqa: ARG002
        """Unregister an agent, and close the shared client when no agent uses the tools any more."""
        self._consumers.discard(consumer_id)
        if not self._consumers:
            self.close()

    def close(self) -> None:
        """Close the shared client. Calling it again does nothing."""
        if not self._closed:
            self._closed = True
            self._context.client.client.http_client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
