"""Shared fixtures and mock payloads for strands-apify tests.

Pytest auto-discovers fixtures defined here, so every test module in this
directory can use ``mock_apify_client`` and ``mock_apify_env`` without an
explicit import. Mock payload constants (``MOCK_ACTOR_RUN`` etc.) are
imported explicitly by test modules that need them.
"""

import threading
from typing import Any
from unittest.mock import MagicMock

import pytest
from apify_client._models import Run

# Shaped like a real `GET /v2/actor-runs/{id}` response and validated into the `Run` model that `.call()` returns.
MOCK_ACTOR_RUN = Run.model_validate(
    {
        'id': 'run-HG7ml5fB1hCp8YEBA',
        'actId': 'actor~my-scraper',
        'userId': 'user-abc123',
        'startedAt': '2026-03-15T14:30:00.000Z',
        'finishedAt': '2026-03-15T14:35:22.000Z',
        'status': 'SUCCEEDED',
        'statusMessage': 'Actor finished successfully',
        'meta': {'origin': 'API'},
        'generalAccess': 'FOLLOW_USER_SETTING',
        'stats': {'computeUnits': 0.01, 'restartCount': 0, 'resurrectCount': 0},
        'options': {'build': 'latest', 'timeoutSecs': 300, 'memoryMbytes': 1024, 'diskMbytes': 2048},
        'buildId': 'build-Zx8Kq2fB1hCp8YEBA',
        'buildNumber': '1.2.3',
        'defaultDatasetId': 'dataset-WkC9gct8rq1uR5vDZ',
        'defaultKeyValueStoreId': 'kvs-Xb3A8gct8rq1uR5vD',
        'defaultRequestQueueId': 'rq-Pq7Lm2gct8rq1uR5v',
    }
)

MOCK_FAILED_RUN = MOCK_ACTOR_RUN.model_copy(
    update={'status': 'FAILED', 'status_message': 'Actor failed with an error'},
)

MOCK_TIMED_OUT_RUN = MOCK_ACTOR_RUN.model_copy(
    update={'status': 'TIMED-OUT', 'status_message': 'Actor run timed out'},
)

MOCK_DATASET_ITEMS = [
    {'url': 'https://example.com/product/1', 'title': 'Widget A', 'price': 19.99, 'currency': 'USD'},
    {'url': 'https://example.com/product/2', 'title': 'Widget B', 'price': 29.99, 'currency': 'USD'},
    {'url': 'https://example.com/product/3', 'title': 'Widget C', 'price': 39.99, 'currency': 'EUR'},
]


@pytest.fixture
def mock_apify_client() -> MagicMock:
    """Create a mock ApifyClient with pre-configured Actor / task / dataset responses.

    All three sub-clients (``actor``, ``task``, ``dataset``) are wired up so
    a single fixture covers core, search/crawling, and social-media tools.
    """
    client = MagicMock()

    mock_actor = MagicMock()
    mock_actor.call.return_value = MOCK_ACTOR_RUN
    client.actor.return_value = mock_actor

    mock_task = MagicMock()
    mock_task.call.return_value = MOCK_ACTOR_RUN
    client.task.return_value = mock_task

    mock_dataset = MagicMock()
    mock_list_result = MagicMock()
    mock_list_result.items = MOCK_DATASET_ITEMS
    mock_dataset.list_items.return_value = mock_list_result
    client.dataset.return_value = mock_dataset

    return client


@pytest.fixture(autouse=True)
def default_ceilings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every test against the default ceilings, whatever `STRANDS_APIFY_MAX_*` the developer's shell exports."""
    for env_var in (
        'STRANDS_APIFY_MAX_TIMEOUT_SECS',
        'STRANDS_APIFY_MAX_MEMORY_MBYTES',
        'STRANDS_APIFY_MAX_ITEMS',
        'STRANDS_APIFY_MAX_CRAWL_DEPTH',
        'STRANDS_APIFY_MAX_TOTAL_CHARGE_USD',
    ):
        monkeypatch.delenv(env_var, raising=False)


@pytest.fixture(autouse=True)
def plain_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn off the untrusted content markers, so tests can parse the JSON. `test_untrusted_output.py` covers them."""
    monkeypatch.setenv('STRANDS_APIFY_MARK_OUTPUT_UNTRUSTED', '0')


@pytest.fixture
def mock_apify_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set required Apify environment variables."""
    monkeypatch.setenv('APIFY_TOKEN', 'apify_api_test-token-12345')


class _PausingSet(set):
    """A consumer set that pauses once, right after it reports being empty, until `resume` is set.

    `remove_consumer` reads the set's size to decide whether the last agent left, so the pause opens the window between
    that check and the close, where another thread can register an agent.
    """

    def __init__(self, items: set, *, paused: threading.Event, resume: threading.Event) -> None:
        super().__init__(items)
        self._paused = paused
        self._resume = resume

    def __len__(self) -> int:
        size = super().__len__()
        if size == 0 and not self._paused.is_set():
            self._paused.set()
            self._resume.wait(5)
        return size


def register_during_the_last_close(apify_tools: Any) -> None:
    """Remove the only agent on one thread and, while that thread is between its emptiness check and the close,
    register another agent on a second thread, as overlapping requests of a threaded server can.
    """
    apify_tools.add_consumer('agent-a')
    paused, resume = threading.Event(), threading.Event()
    apify_tools._consumers = _PausingSet(apify_tools._consumers, paused=paused, resume=resume)

    remover = threading.Thread(target=apify_tools.remove_consumer, args=('agent-a',))
    remover.start()
    assert paused.wait(5)
    adder = threading.Thread(target=apify_tools.add_consumer, args=('agent-b',))
    adder.start()
    # Without a lock the registration finishes inside the window; with one it waits for the close.
    adder.join(0.2)
    resume.set()
    remover.join(5)
    adder.join(5)
    assert not remover.is_alive()
    assert not adder.is_alive()
