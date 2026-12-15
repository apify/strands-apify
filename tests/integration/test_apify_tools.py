"""Integration tests for `ApifyTools` and `ApifyToolsAsync` against the Apify platform.

They take the token as an argument, with `APIFY_TOKEN` removed from the environment, and skip without it. Keep Actor
runs few and small: `apify/hello-world` is free, and Web Fetch fetches one Apify-owned page.
"""

import asyncio
import json
import os
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock

import pytest
from apify_client import ApifyClient
from strands import Agent

from strands_apify import ApifyTools, ApifyToolsAsync

pytestmark = pytest.mark.skipif(not os.environ.get('APIFY_TOKEN'), reason='APIFY_TOKEN is not set')

HELLO_WORLD = 'apify/hello-world'
CHARGE_LIMIT = Decimal('0.05')


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> str:
    """Return the token and remove it from the environment, so only the explicit argument can supply it."""
    value = os.environ['APIFY_TOKEN']
    monkeypatch.delenv('APIFY_TOKEN')
    return value


def _payload(result: dict[str, Any]) -> Any:
    text = result['content'][0]['text']
    assert result['status'] == 'success', text
    return json.loads(text)


def _run_charge_limit(token: str, run_id: str) -> Decimal | None:
    run = ApifyClient(token).run(run_id).get()
    assert run is not None
    limit = run.options.max_total_charge_usd
    return None if limit is None else Decimal(str(limit))


def test_apify_tools_runs_with_its_token_and_settings(token: str) -> None:
    with ApifyTools(apify_token=token, max_total_charge_usd=CHARGE_LIMIT, mark_output_untrusted=False) as apify:
        tool = next(t for t in apify.tools if t.tool_name == 'apify_run_actor_and_get_dataset')
        result = _payload(tool(actor_id=HELLO_WORLD, timeout_secs=120, memory_mbytes=128))

    assert result['status'] == 'SUCCEEDED'
    assert isinstance(result['items'], list)
    assert _run_charge_limit(token, result['run_id']) == CHARGE_LIMIT


def test_apify_tools_async_runs_across_event_loops(token: str) -> None:
    """An agent runs each direct tool call in its own event loop, so the shared async client has to work across them."""
    apify = ApifyToolsAsync(apify_token=token, max_total_charge_usd=CHARGE_LIMIT, mark_output_untrusted=False)
    agent = Agent(tools=[apify], model=MagicMock())
    try:
        run = _payload(
            agent.tool.apify_run_actor_and_get_dataset(
                actor_id=HELLO_WORLD, timeout_secs=120, memory_mbytes=128, record_direct_tool_call=False
            )
        )
        page = _payload(agent.tool.apify_web_fetch(url='https://docs.apify.com/', record_direct_tool_call=False))
    finally:
        agent.cleanup()

    assert run['status'] == 'SUCCEEDED'
    assert _run_charge_limit(token, run['run_id']) == CHARGE_LIMIT
    assert page['http_status'] == 200
    assert 'Apify' in page['title']


def test_an_invalid_token_returns_an_error_from_both_classes() -> None:
    sync_tool = next(
        t for t in ApifyTools(apify_token='apify_api_invalid-token').tools if t.tool_name == 'apify_get_dataset_items'
    )
    async_tools = ApifyToolsAsync(apify_token='apify_api_invalid-token')
    async_tool = next(t for t in async_tools.tools if t.tool_name == 'apify_get_dataset_items')

    sync_result = sync_tool(dataset_id='nonexistent-dataset')
    async_result = asyncio.run(async_tool(dataset_id='nonexistent-dataset'))

    for result in (sync_result, async_result):
        assert result['status'] == 'error'
        assert 'Authentication failed' in result['content'][0]['text']
