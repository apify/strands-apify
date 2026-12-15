"""`ApifyTools` gives an agent the Apify tools with an explicit token, one shared client and its own settings.

It is a Strands `ToolProvider`, so an agent closes the shared client on `agent.cleanup()`.
"""

import asyncio
import json
from collections.abc import Iterator
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from apify_client.errors import ApifyApiError
from conftest import MOCK_ACTOR_RUN, MOCK_DATASET_ITEMS, register_during_the_last_close

import strands_apify
from strands_apify import (
    APIFY_ALL_TOOLS,
    APIFY_CORE_TOOLS,
    APIFY_SEARCH_TOOLS,
    APIFY_SOCIAL_TOOLS,
    ApifyTools,
    apify_get_dataset_items,
)

TOKEN = 'apify_api_explicit-token'


@pytest.fixture
def apify_client_cls(mock_apify_client: MagicMock) -> Iterator[MagicMock]:
    with patch('strands_apify._utils.ApifyClient', return_value=mock_apify_client) as client_cls:
        yield client_cls


def _tool(apify_tools: ApifyTools, name: str):  # noqa: ANN202
    return next(t for t in apify_tools.tools if t.tool_name == name)


def _text(result: dict) -> str:
    return result['content'][0]['text']


# --- Token and client ---


def test_the_explicit_token_is_used(monkeypatch: pytest.MonkeyPatch, apify_client_cls: MagicMock) -> None:
    monkeypatch.delenv('APIFY_TOKEN', raising=False)

    ApifyTools(apify_token=TOKEN)

    apify_client_cls.assert_called_once_with(
        TOKEN,
        headers={'x-apify-integration-platform': 'strands-agents'},
        user_agent_suffix='Origin/strands',
    )


@pytest.mark.usefixtures('mock_apify_env')
def test_the_token_falls_back_to_the_environment(apify_client_cls: MagicMock) -> None:
    ApifyTools()

    assert apify_client_cls.call_args.args == ('apify_api_test-token-12345',)


def test_a_missing_token_fails_on_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('APIFY_TOKEN', raising=False)

    with pytest.raises(ValueError, match='APIFY_TOKEN') as error:
        ApifyTools()

    assert 'apify_token' in str(error.value)


@pytest.mark.usefixtures('mock_apify_env')
def test_an_empty_token_fails_instead_of_using_the_environment() -> None:
    """An unset secret passed as `''` must not silently use the token of whatever account the environment has."""
    with pytest.raises(ValueError, match='apify_token is empty'):
        ApifyTools(apify_token='')


def test_an_authentication_error_names_both_token_sources(mock_apify_client: MagicMock) -> None:
    response = MagicMock(status_code=401, text='Unauthorized')
    response.json.return_value = {'error': {'type': 'test-error', 'message': 'Unauthorized'}}
    mock_apify_client.dataset.return_value.list_items.side_effect = ApifyApiError(response, attempt=1)
    with patch('strands_apify._utils.ApifyClient', return_value=mock_apify_client):
        result = _tool(ApifyTools(apify_token=TOKEN), 'apify_get_dataset_items')(dataset_id='dataset-1')

    assert 'APIFY_TOKEN' in _text(result)
    assert 'apify_token' in _text(result)


def test_tool_calls_share_one_client(apify_client_cls: MagicMock, mock_apify_client: MagicMock) -> None:
    apify_tools = ApifyTools(apify_token=TOKEN)

    _tool(apify_tools, 'apify_get_dataset_items')(dataset_id='dataset-1')
    _tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper')

    apify_client_cls.assert_called_once()
    mock_apify_client.dataset.assert_called_once_with('dataset-1')
    mock_apify_client.actor.assert_called_once_with('actor/my-scraper')


@pytest.mark.usefixtures('apify_client_cls')
def test_module_level_tools_keep_using_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """An `ApifyTools` instance doesn't leak its token or client into the module-level tools."""
    monkeypatch.delenv('APIFY_TOKEN', raising=False)
    apify_tools = ApifyTools(apify_token=TOKEN)
    _tool(apify_tools, 'apify_get_dataset_items')(dataset_id='dataset-1')

    result = apify_get_dataset_items(dataset_id='dataset-1')

    assert result['status'] == 'error'
    assert 'APIFY_TOKEN' in _text(result)


# --- Tool selection ---


@pytest.mark.parametrize(
    ('selection', 'expected'),
    [
        (None, APIFY_CORE_TOOLS),
        ('core', APIFY_CORE_TOOLS),
        ('search', APIFY_SEARCH_TOOLS),
        ('social', APIFY_SOCIAL_TOOLS),
        ('all', APIFY_ALL_TOOLS),
        (
            ['apify_web_fetch', 'apify_google_search_scraper'],
            [strands_apify.apify_web_fetch, strands_apify.apify_google_search_scraper],
        ),
    ],
)
@pytest.mark.usefixtures('apify_client_cls')
def test_tools_selects_a_preset_or_names(selection: str | list[str] | None, expected: list) -> None:
    apify_tools = ApifyTools(apify_token=TOKEN) if selection is None else ApifyTools(apify_token=TOKEN, tools=selection)

    assert [t.tool_name for t in apify_tools.tools] == [t.tool_name for t in expected]


@pytest.mark.parametrize(
    ('selection', 'expected'),
    [
        (APIFY_SEARCH_TOOLS, [t.tool_name for t in APIFY_SEARCH_TOOLS]),
        ([strands_apify.apify_web_fetch, 'apify_youtube_scraper'], ['apify_web_fetch', 'apify_youtube_scraper']),
    ],
)
@pytest.mark.usefixtures('apify_client_cls')
def test_tools_accepts_tool_objects(selection: list, expected: list[str]) -> None:
    """The presets are lists of tools, so `tools=APIFY_SEARCH_TOOLS` is an easy thing to write."""
    apify_tools = ApifyTools(apify_token=TOKEN, tools=selection)

    assert [t.tool_name for t in apify_tools.tools] == expected


@pytest.mark.parametrize('selection', ['everything', ['apify_web_fetch', 'apify_scrape_url'], [], [42]])
@pytest.mark.usefixtures('apify_client_cls')
def test_an_unknown_selection_fails_on_construction(selection: str | list) -> None:
    with pytest.raises(ValueError, match='tools'):
        ApifyTools(apify_token=TOKEN, tools=selection)


@pytest.mark.usefixtures('apify_client_cls')
def test_the_tools_have_the_same_specs_as_the_module_level_tools() -> None:
    """The LLM sees the same names, descriptions and parameters either way."""
    apify_tools = ApifyTools(apify_token=TOKEN, tools='all')

    assert [t.tool_spec for t in apify_tools.tools] == [t.tool_spec for t in APIFY_ALL_TOOLS]


# --- Settings ---


@pytest.mark.parametrize('limit', [Decimal('0.25'), 0.25, '0.25'])
def test_the_charge_limit_argument_reaches_every_run(
    monkeypatch: pytest.MonkeyPatch,
    apify_client_cls: MagicMock,  # noqa: ARG001
    mock_apify_client: MagicMock,
    limit: Decimal | float | str,
) -> None:
    monkeypatch.setenv('STRANDS_APIFY_MAX_TOTAL_CHARGE_USD', '5')
    apify_tools = ApifyTools(apify_token=TOKEN, tools='all', max_total_charge_usd=limit)

    _tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper')
    _tool(apify_tools, 'apify_run_task')(task_id='user~my-task')

    assert mock_apify_client.actor.return_value.call.call_args.kwargs['max_total_charge_usd'] == Decimal('0.25')
    assert mock_apify_client.task.return_value.call.call_args.kwargs['max_total_charge_usd'] == Decimal('0.25')


def test_without_the_argument_the_charge_limit_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
    apify_client_cls: MagicMock,  # noqa: ARG001
    mock_apify_client: MagicMock,
) -> None:
    monkeypatch.setenv('STRANDS_APIFY_MAX_TOTAL_CHARGE_USD', '0.5')
    apify_tools = ApifyTools(apify_token=TOKEN)

    _tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper')

    assert mock_apify_client.actor.return_value.call.call_args.kwargs['max_total_charge_usd'] == Decimal('0.5')


@pytest.mark.parametrize('limit', [0, -1, 'abc', float('nan'), float('inf')])
@pytest.mark.usefixtures('apify_client_cls')
def test_an_invalid_charge_limit_fails_on_construction(limit: float | str) -> None:
    with pytest.raises(ValueError, match='max_total_charge_usd'):
        ApifyTools(apify_token=TOKEN, max_total_charge_usd=limit)


@pytest.mark.parametrize(
    ('argument', 'env_value', 'marked'), [(True, '0', True), (False, '1', False), (None, '1', True)]
)
@pytest.mark.usefixtures('apify_client_cls')
def test_the_marking_argument_overrides_the_environment(
    monkeypatch: pytest.MonkeyPatch,
    argument: bool | None,  # noqa: FBT001
    env_value: str,
    marked: bool,  # noqa: FBT001
) -> None:
    monkeypatch.setenv('STRANDS_APIFY_MARK_OUTPUT_UNTRUSTED', env_value)
    apify_tools = ApifyTools(apify_token=TOKEN, mark_output_untrusted=argument)

    text = _text(_tool(apify_tools, 'apify_get_dataset_items')(dataset_id='dataset-1'))

    assert text.startswith('<<<EXTERNAL_UNTRUSTED_CONTENT') is marked
    if not marked:
        assert json.loads(text) == MOCK_DATASET_ITEMS


@pytest.mark.usefixtures('apify_client_cls')
def test_settings_dont_leak_into_the_module_level_tools(
    monkeypatch: pytest.MonkeyPatch, mock_apify_client: MagicMock
) -> None:
    monkeypatch.setenv('APIFY_TOKEN', 'apify_api_test-token-12345')
    apify_tools = ApifyTools(apify_token=TOKEN, max_total_charge_usd='0.25', mark_output_untrusted=True)
    _tool(apify_tools, 'apify_get_dataset_items')(dataset_id='dataset-1')

    text = _text(apify_get_dataset_items(dataset_id='dataset-1'))
    strands_apify.apify_run_actor(actor_id='actor/my-scraper')

    assert json.loads(text) == MOCK_DATASET_ITEMS
    assert mock_apify_client.actor.return_value.call.call_args.kwargs['max_total_charge_usd'] is None


# --- ToolProvider lifecycle ---


@pytest.mark.usefixtures('apify_client_cls')
def test_load_tools_returns_the_selected_tools() -> None:
    apify_tools = ApifyTools(apify_token=TOKEN, tools='search')

    loaded = asyncio.run(apify_tools.load_tools())

    assert [t.tool_name for t in loaded] == [t.tool_name for t in APIFY_SEARCH_TOOLS]


@pytest.mark.usefixtures('apify_client_cls')
def test_the_client_closes_when_the_last_consumer_is_removed(mock_apify_client: MagicMock) -> None:
    apify_tools = ApifyTools(apify_token=TOKEN)
    apify_tools.add_consumer('agent-1')
    apify_tools.add_consumer('agent-2')

    apify_tools.remove_consumer('agent-1')
    mock_apify_client.http_client.close.assert_not_called()
    apify_tools.remove_consumer('agent-2')
    apify_tools.remove_consumer('agent-2')

    mock_apify_client.http_client.close.assert_called_once()


@pytest.mark.usefixtures('apify_client_cls')
def test_the_context_manager_closes_the_client(mock_apify_client: MagicMock) -> None:
    with ApifyTools(apify_token=TOKEN) as apify_tools:
        assert apify_tools.tools

    mock_apify_client.http_client.close.assert_called_once()


def _client() -> MagicMock:
    client = MagicMock()
    client.actor.return_value.call.return_value = MOCK_ACTOR_RUN
    return client


def test_an_agent_added_after_the_close_gets_a_new_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """One instance shared by agents that come and go, e.g. an agent per request in a web service."""
    first, second = _client(), _client()
    with patch('strands_apify._utils.ApifyClient', side_effect=[first, second]) as client_cls:
        apify_tools = ApifyTools(apify_token=TOKEN, max_total_charge_usd='0.25')
        apify_tools.add_consumer('agent-1')
        apify_tools.remove_consumer('agent-1')
        monkeypatch.setenv('APIFY_TOKEN', 'apify_api_other-account')

        apify_tools.add_consumer('agent-2')
        _tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper')

    first.http_client.close.assert_called_once()
    first.actor.assert_not_called()
    second.actor.assert_called_once_with('actor/my-scraper')
    assert second.actor.return_value.call.call_args.kwargs['max_total_charge_usd'] == Decimal('0.25')
    assert client_cls.call_args.args == (TOKEN,)


def test_the_new_client_closes_with_the_next_last_consumer() -> None:
    first, second = _client(), _client()
    with patch('strands_apify._utils.ApifyClient', side_effect=[first, second]):
        apify_tools = ApifyTools(apify_token=TOKEN)
        apify_tools.add_consumer('agent-1')
        apify_tools.remove_consumer('agent-1')
        apify_tools.add_consumer('agent-2')

        apify_tools.remove_consumer('agent-2')

    first.http_client.close.assert_called_once()
    second.http_client.close.assert_called_once()


def test_an_agent_registering_during_the_last_close_gets_an_open_client() -> None:
    """One instance, an agent per request: the next request's agent can register while the last one is closing."""
    first, second = _client(), _client()
    with patch('strands_apify._utils.ApifyClient', side_effect=[first, second]):
        apify_tools = ApifyTools(apify_token=TOKEN)

        register_during_the_last_close(apify_tools)
        _tool(apify_tools, 'apify_run_actor')(actor_id='actor/my-scraper')

    assert apify_tools._consumers == {'agent-b'}
    assert not apify_tools._closed
    first.http_client.close.assert_called_once()
    second.http_client.close.assert_not_called()
    second.actor.assert_called_once_with('actor/my-scraper')


def test_an_agent_after_a_cleaned_up_agent_uses_a_new_client() -> None:
    from strands import Agent  # noqa: PLC0415

    first, second = _client(), _client()
    with patch('strands_apify._utils.ApifyClient', side_effect=[first, second]):
        apify_tools = ApifyTools(apify_token=TOKEN)
        Agent(tools=[apify_tools], model=MagicMock()).cleanup()

        agent = Agent(tools=[apify_tools], model=MagicMock())
        result = agent.tool.apify_run_actor(actor_id='actor/my-scraper', record_direct_tool_call=False)

    assert result['status'] == 'success'
    first.http_client.close.assert_called_once()
    second.actor.assert_called_once_with('actor/my-scraper')


@pytest.mark.usefixtures('apify_client_cls')
def test_an_agent_registers_the_tools() -> None:
    from strands import Agent  # noqa: PLC0415

    apify_tools = ApifyTools(apify_token=TOKEN, tools='core')
    agent = Agent(tools=[apify_tools], model=MagicMock())

    assert sorted(agent.tool_names) == sorted(t.tool_name for t in APIFY_CORE_TOOLS)
