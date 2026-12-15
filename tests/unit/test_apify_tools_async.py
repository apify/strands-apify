"""`ApifyToolsAsync` has the tools of `ApifyTools` as `async` functions on `ApifyClientAsync`.

A long Actor run then doesn't hold a worker thread. Every tool must call the platform the same way and return the same
result as its sync twin, so most tests run both and compare.
"""

import asyncio
import inspect
import json
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import impit
import pytest
from conftest import MOCK_ACTOR_RUN, MOCK_DATASET_ITEMS, MOCK_FAILED_RUN, register_during_the_last_close

from strands_apify import APIFY_ALL_TOOLS, APIFY_SEARCH_TOOLS, APIFY_SOCIAL_TOOLS, ApifyTools, ApifyToolsAsync

TOKEN = 'apify_api_explicit-token'

# One call per tool with arguments that pass validation, covering every tool.
CALLS: list[tuple[str, dict[str, Any]]] = [
    (
        'apify_run_actor',
        {'actor_id': 'actor/my-scraper', 'run_input': {'a': 1}, 'memory_mbytes': 1000, 'build': 'beta'},
    ),
    ('apify_get_dataset_items', {'dataset_id': 'dataset-1', 'limit': 5, 'offset': 2}),
    ('apify_run_actor_and_get_dataset', {'actor_id': 'actor/my-scraper', 'dataset_items_limit': 3}),
    ('apify_run_task', {'task_id': 'user~my-task', 'task_input': {'b': 2}, 'timeout_secs': 60}),
    ('apify_run_task_and_get_dataset', {'task_id': 'user~my-task', 'dataset_items_offset': 1}),
    ('apify_instagram_scraper', {'search_query': 'cooking', 'results_limit': 5}),
    ('apify_linkedin_profile_posts', {'profile_url': 'https://www.linkedin.com/in/someone'}),
    ('apify_linkedin_profile_search', {'search_query': 'engineer', 'locations': ['Prague']}),
    ('apify_linkedin_profile_detail', {'profile_url': 'someone', 'include_email': True}),
    ('apify_twitter_scraper', {'twitter_handles': ['apify'], 'sort': 'Top'}),
    ('apify_tiktok_scraper', {'hashtags': ['fyp']}),
    ('apify_facebook_posts_scraper', {'page_url': 'https://www.facebook.com/apify', 'only_posts_newer_than': '1 week'}),
    ('apify_google_search_scraper', {'search_query': 'apify', 'results_limit': 25, 'country_code': 'cz'}),
    ('apify_google_places_scraper', {'search_query': 'coffee', 'include_reviews': True}),
    ('apify_youtube_scraper', {'urls': ['https://www.youtube.com/watch?v=1']}),
    ('apify_website_content_crawler', {'start_url': 'https://example.com', 'max_pages': 3, 'max_depth': 1}),
    ('apify_ecommerce_scraper', {'url': 'https://example.com/list', 'url_type': 'listing'}),
]


def _async_client() -> MagicMock:
    """An `ApifyClientAsync` stand-in that returns the same payloads as the sync `mock_apify_client` fixture."""
    client = MagicMock()
    client.token = TOKEN
    client.actor.return_value.call = AsyncMock(return_value=MOCK_ACTOR_RUN)
    client.task.return_value.call = AsyncMock(return_value=MOCK_ACTOR_RUN)
    client.dataset.return_value.list_items = AsyncMock(return_value=MagicMock(items=MOCK_DATASET_ITEMS))
    client.http_client.aclose = AsyncMock()
    return client


@pytest.fixture
def async_client() -> Iterator[MagicMock]:
    client = _async_client()
    with patch('strands_apify._utils.ApifyClientAsync', return_value=client) as client_cls:
        client.cls = client_cls
        yield client


@pytest.fixture
def sync_client(mock_apify_client: MagicMock) -> Iterator[MagicMock]:
    with patch('strands_apify._utils.ApifyClient', return_value=mock_apify_client):
        yield mock_apify_client


def _tool(apify_tools: ApifyTools | ApifyToolsAsync, name: str):  # noqa: ANN202
    return next(t for t in apify_tools.tools if t.tool_name == name)


def _calls(client: MagicMock) -> list:
    """Every call the tool made to the platform client, with its arguments."""
    return [c for c in client.mock_calls if not c[0].startswith('http_client')]


# --- Equivalence with the sync tools ---


def test_every_tool_has_an_async_twin_with_the_same_spec(async_client: MagicMock) -> None:  # noqa: ARG001
    async_tools = ApifyToolsAsync(apify_token=TOKEN, tools='all')

    assert [t.tool_spec for t in async_tools.tools] == [t.tool_spec for t in APIFY_ALL_TOOLS]
    coroutine = _tool(async_tools, 'apify_get_dataset_items')(dataset_id='dataset-1')
    assert inspect.iscoroutine(coroutine)
    coroutine.close()


@pytest.mark.parametrize(('name', 'kwargs'), CALLS, ids=[c[0] for c in CALLS])
def test_the_async_tool_calls_the_platform_like_the_sync_tool(
    async_client: MagicMock, sync_client: MagicMock, name: str, kwargs: dict[str, Any]
) -> None:
    sync_result = _tool(ApifyTools(apify_token=TOKEN, tools='all'), name)(**kwargs)
    async_result = asyncio.run(_tool(ApifyToolsAsync(apify_token=TOKEN, tools='all'), name)(**kwargs))

    assert async_result == sync_result
    assert async_result['status'] == 'success'
    assert _calls(async_client) == _calls(sync_client)


def test_web_fetch_matches_the_sync_tool(async_client: MagicMock) -> None:  # noqa: ARG001
    body = {'fetch': {'httpStatusCode': 200, 'loadedUrl': 'https://example.com/'}, 'metadata': {'title': 'Example'}}
    body['markdown'] = '# Example'
    kwargs = {'url': 'https://example.com', 'formats': ['markdown'], 'headers': {'X': '1'}, 'wait_ms': 10}

    with (
        patch('strands_apify._utils.ApifyClient', return_value=MagicMock(token=TOKEN)),
        patch('strands_apify._utils.impit.Client') as sync_cls,
    ):
        sync_cls.return_value.__enter__.return_value.post.return_value = impit.Response(
            200, content=json.dumps(body).encode()
        )
        sync_result = _tool(ApifyTools(apify_token=TOKEN), 'apify_web_fetch')(**kwargs)
    with patch('strands_apify._utils.impit.AsyncClient') as async_cls:
        post = async_cls.return_value.__aenter__.return_value.post = AsyncMock(
            return_value=impit.Response(200, content=json.dumps(body).encode())
        )
        async_result = asyncio.run(_tool(ApifyToolsAsync(apify_token=TOKEN), 'apify_web_fetch')(**kwargs))

    assert async_result == sync_result
    assert async_result['status'] == 'success'
    assert post.call_args == sync_cls.return_value.__enter__.return_value.post.call_args
    assert async_cls.call_args == sync_cls.call_args


def test_a_web_fetch_transport_error_is_reported(async_client: MagicMock) -> None:  # noqa: ARG001
    with patch('strands_apify._utils.impit.AsyncClient') as async_cls:
        async_cls.return_value.__aenter__.return_value.post = AsyncMock(
            side_effect=impit.ConnectError('refused\ndetail')
        )
        result = asyncio.run(_tool(ApifyToolsAsync(apify_token=TOKEN), 'apify_web_fetch')(url='https://example.com'))

    assert result['status'] == 'error'
    assert 'Request to Web Fetch at https://web-fetch.apify.actor/ failed: refused' in result['content'][0]['text']


@pytest.mark.parametrize('tool', [*APIFY_SOCIAL_TOOLS, *APIFY_SEARCH_TOOLS], ids=lambda t: t.tool_name)
def test_each_job_builder_takes_the_tool_parameters_by_keyword(tool: Any) -> None:
    """Both tools pass their arguments to the builder by name, so a parameter can't bind to the wrong one.

    Without defaults of its own, a builder can't silently use a value that differs from the tool's default.
    """
    func = inspect.unwrap(tool)
    builder = getattr(inspect.getmodule(func), f'_{tool.tool_name.removeprefix("apify_")}_job')
    parameters = inspect.signature(builder).parameters.values()

    assert [p.name for p in parameters] == list(inspect.signature(func).parameters)
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters)
    assert all(p.default is inspect.Parameter.empty for p in parameters)


# --- Errors ---


def test_invalid_input_returns_an_error_without_calling_the_platform(async_client: MagicMock) -> None:
    tool = _tool(ApifyToolsAsync(apify_token=TOKEN, tools='social'), 'apify_twitter_scraper')

    result = asyncio.run(tool(sort='Oldest', twitter_handles=['apify']))

    assert result['status'] == 'error'
    assert 'sort' in result['content'][0]['text']
    async_client.actor.return_value.call.assert_not_called()


def test_a_failed_run_returns_an_error(async_client: MagicMock) -> None:
    async_client.actor.return_value.call.return_value = MOCK_FAILED_RUN

    result = asyncio.run(_tool(ApifyToolsAsync(apify_token=TOKEN), 'apify_run_actor')(actor_id='actor/my-scraper'))

    assert result['status'] == 'error'
    assert 'FAILED' in result['content'][0]['text']


def test_a_missing_token_fails_on_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('APIFY_TOKEN', raising=False)

    with pytest.raises(ValueError, match='APIFY_TOKEN'):
        ApifyToolsAsync()


@pytest.mark.parametrize('cls', [ApifyTools, ApifyToolsAsync])
def test_a_missing_apify_client_fails_on_construction(cls: type) -> None:
    with patch('strands_apify._utils.HAS_APIFY_CLIENT', new=False), pytest.raises(ImportError, match='apify-client'):
        cls(apify_token=TOKEN)


# --- Client and settings ---


def test_the_client_gets_the_token_header_and_user_agent_marker(
    monkeypatch: pytest.MonkeyPatch, async_client: MagicMock
) -> None:
    monkeypatch.delenv('APIFY_TOKEN', raising=False)

    ApifyToolsAsync(apify_token=TOKEN)

    async_client.cls.assert_called_once_with(
        TOKEN,
        headers={'x-apify-integration-platform': 'strands-agents'},
        user_agent_suffix='Origin/strands',
    )


def test_the_charge_limit_argument_reaches_the_run(async_client: MagicMock) -> None:
    tool = _tool(ApifyToolsAsync(apify_token=TOKEN, max_total_charge_usd='0.25'), 'apify_run_task')

    asyncio.run(tool(task_id='user~my-task'))

    assert str(async_client.task.return_value.call.call_args.kwargs['max_total_charge_usd']) == '0.25'


def test_marking_is_on_unless_turned_off(monkeypatch: pytest.MonkeyPatch, async_client: MagicMock) -> None:  # noqa: ARG001
    monkeypatch.delenv('STRANDS_APIFY_MARK_OUTPUT_UNTRUSTED')

    marked = asyncio.run(_tool(ApifyToolsAsync(apify_token=TOKEN), 'apify_get_dataset_items')(dataset_id='d'))
    plain = asyncio.run(
        _tool(ApifyToolsAsync(apify_token=TOKEN, mark_output_untrusted=False), 'apify_get_dataset_items')(
            dataset_id='d'
        )
    )

    assert marked['content'][0]['text'].startswith('<<<EXTERNAL_UNTRUSTED_CONTENT id=')
    assert json.loads(plain['content'][0]['text']) == MOCK_DATASET_ITEMS


# --- Lifecycle ---


def test_aclose_and_the_async_context_manager_close_the_client(async_client: MagicMock) -> None:
    async def use() -> None:
        async with ApifyToolsAsync(apify_token=TOKEN) as apify_tools:
            assert apify_tools.tools

    asyncio.run(use())

    async_client.http_client.aclose.assert_awaited_once()


def test_the_last_consumer_closes_the_client_without_a_running_loop(async_client: MagicMock) -> None:
    apify_tools = ApifyToolsAsync(apify_token=TOKEN)
    apify_tools.add_consumer('agent-1')

    apify_tools.remove_consumer('agent-1')
    apify_tools.remove_consumer('agent-1')

    async_client.http_client.aclose.assert_awaited_once()


def test_the_last_consumer_closes_the_client_inside_a_running_loop(async_client: MagicMock) -> None:
    async def remove() -> None:
        apify_tools = ApifyToolsAsync(apify_token=TOKEN)
        apify_tools.add_consumer('agent-1')
        apify_tools.remove_consumer('agent-1')
        await asyncio.sleep(0)

    asyncio.run(remove())

    async_client.http_client.aclose.assert_awaited_once()


def test_an_agent_added_after_the_close_gets_a_new_client() -> None:
    first, second = _async_client(), _async_client()
    with patch('strands_apify._utils.ApifyClientAsync', side_effect=[first, second]):
        apify_tools = ApifyToolsAsync(apify_token=TOKEN, max_total_charge_usd='0.25')
        apify_tools.add_consumer('agent-1')
        apify_tools.remove_consumer('agent-1')

        apify_tools.add_consumer('agent-2')
        result = asyncio.run(_tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper'))

    assert result['status'] == 'success'
    first.http_client.aclose.assert_awaited_once()
    first.actor.assert_not_called()
    second.actor.assert_called_once_with('actor/my-scraper')
    assert second.actor.return_value.call.call_args.kwargs['max_total_charge_usd'] == Decimal('0.25')


def test_an_agent_registering_during_the_last_close_gets_an_open_client() -> None:
    first, second = _async_client(), _async_client()
    with patch('strands_apify._utils.ApifyClientAsync', side_effect=[first, second]):
        apify_tools = ApifyToolsAsync(apify_token=TOKEN)

        register_during_the_last_close(apify_tools)
        result = asyncio.run(_tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper'))

    assert result['status'] == 'success'
    assert apify_tools._consumers == {'agent-b'}
    assert not apify_tools._closed
    first.http_client.aclose.assert_awaited_once()
    second.http_client.aclose.assert_not_awaited()
    second.actor.assert_called_once_with('actor/my-scraper')


def test_a_scheduled_close_closes_the_old_client_not_the_reopened_one() -> None:
    """Inside a running loop the close only runs later, so an agent can register before it does."""
    first, second = _async_client(), _async_client()

    async def reopen_before_the_close_runs() -> None:
        apify_tools = ApifyToolsAsync(apify_token=TOKEN)
        apify_tools.add_consumer('agent-1')
        apify_tools.remove_consumer('agent-1')
        apify_tools.add_consumer('agent-2')
        await asyncio.sleep(0)

    with patch('strands_apify._utils.ApifyClientAsync', side_effect=[first, second]):
        asyncio.run(reopen_before_the_close_runs())

    first.http_client.aclose.assert_awaited_once()
    second.http_client.aclose.assert_not_awaited()


def test_an_agent_calls_the_async_tools(async_client: MagicMock) -> None:
    from strands import Agent  # noqa: PLC0415

    agent = Agent(tools=[ApifyToolsAsync(apify_token=TOKEN)], model=MagicMock())

    # Each direct call runs in its own event loop, so the shared client has to work across loops.
    first = agent.tool.apify_get_dataset_items(dataset_id='dataset-1', record_direct_tool_call=False)
    second = agent.tool.apify_run_actor(actor_id='actor/my-scraper', record_direct_tool_call=False)

    assert first['status'] == 'success'
    assert second['status'] == 'success'
    assert async_client.cls.call_count == 1
