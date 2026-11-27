"""Core Apify platform tools for Strands Agents.

Available Tools:
---------------
- apify_run_actor: Run any Apify Actor with custom input
- apify_get_dataset_items: Fetch items from an Apify dataset with pagination
- apify_run_actor_and_get_dataset: Run an Actor and fetch results in one step
- apify_run_task: Run a saved Actor task with optional input overrides
- apify_run_task_and_get_dataset: Run a task and fetch results in one step
- apify_web_fetch: Fetch a single URL as Markdown, HTML, text, links or raw content
"""

import json
from typing import Any

from rich.markup import escape
from strands import tool

from ._utils import (
    DEFAULT_DATASET_ITEMS_LIMIT,
    DEFAULT_TIMEOUT_SECS,
    DEFAULT_WEB_FETCH_TIMEOUT_SECS,
    WEB_FETCH_ACTOR,
    WebFetchFormat,
    _ApifyToolClientAsync,
    _AsyncToolImpl,
    _check_dependency,
    _error_result,
    _success_result,
    _tool_client,
)


def _run_actor_success(actor_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """Return the tool result of `apify_run_actor`."""
    return _success_result(
        text=json.dumps(result, indent=2, default=str),
        panel_body=(
            f'[green]Actor run completed[/green]\n'
            f'Actor: {actor_id}\n'
            f'Run ID: {result["run_id"]}\n'
            f'Status: {result["status"]}\n'
            f'Dataset ID: {result["dataset_id"]}'
        ),
        panel_title='Apify: Run Actor',
    )


@tool
def apify_run_actor(
    actor_id: str,
    run_input: dict[str, Any] | None = None,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
    memory_mbytes: int | None = None,
    build: str | None = None,
) -> dict[str, Any]:
    """Run any Apify Actor and return the run metadata as JSON.

    An Actor is a serverless cloud app on the Apify platform - it takes JSON input,
    runs the scraping or automation job, and writes results to a dataset. This tool
    executes the Actor synchronously and returns run metadata only (run_id, status,
    dataset_id, timestamps). Use apify_run_actor_and_get_dataset to also fetch the
    output data in one call, or apify_web_fetch for quick single-URL extraction.

    Common Actors:
    - "apify/website-content-crawler" - scrape websites and extract content as Markdown
    - "apify/web-scraper" - general-purpose web scraper with JS rendering
    - "apify/google-search-scraper" - scrape Google search results

    Args:
        actor_id: Actor identifier in "username/actor-name" format,
            e.g. "apify/website-content-crawler". Find Actors at https://apify.com/store.
        run_input: JSON-serializable input for the Actor. Each Actor defines its own
            input schema - check the Actor README on Apify Store for required fields.
        timeout_secs: Maximum time in seconds to wait for the Actor run to finish (clamped to 600 max by default).
            Defaults to 300.
        memory_mbytes: Memory allocation in MB for the Actor run, a power of 2 (clamped to 32768 max by default).
            Uses Actor default `memory` value if not set.
        build: Actor build tag or number to run a specific version. Uses latest build if not set.

    Returns:
        Dict with status and content containing run metadata: run_id, status, dataset_id,
        started_at, finished_at.
    """
    try:
        _check_dependency()
        client = _tool_client()
        result = client.run_actor(
            actor_id=actor_id,
            run_input=run_input,
            timeout_secs=timeout_secs,
            memory_mbytes=memory_mbytes,
            build=build,
        )
        return _run_actor_success(actor_id, result)
    except Exception as e:
        return _error_result(e, 'apify_run_actor')


def _get_dataset_items_success(dataset_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the tool result of `apify_get_dataset_items`."""
    return _success_result(
        text=json.dumps(items, indent=2, default=str),
        untrusted_source=f'apify:dataset/{dataset_id}',
        panel_body=(f'[green]Dataset items retrieved[/green]\nDataset ID: {dataset_id}\nItems returned: {len(items)}'),
        panel_title='Apify: Dataset Items',
    )


@tool
def apify_get_dataset_items(
    dataset_id: str,
    limit: int = DEFAULT_DATASET_ITEMS_LIMIT,
    offset: int = 0,
) -> dict[str, Any]:
    """Fetch items from an existing Apify dataset and return them as JSON.

    Every Actor run writes its output to a dataset - a structured, append-only store
    for tabular data. Use the dataset_id from the run metadata returned by apify_run_actor
    or apify_run_task. Use offset for pagination through large datasets.

    Args:
        dataset_id: The Apify dataset ID to fetch items from.
        limit: Maximum number of items to return (clamped to 1000 max by default). Defaults to 100.
        offset: Number of items to skip for pagination. Defaults to 0.

    Returns:
        Dict with status and content containing an array of dataset items.
    """
    try:
        _check_dependency()
        client = _tool_client()
        items = client.get_dataset_items(dataset_id=dataset_id, limit=limit, offset=offset)
        return _get_dataset_items_success(dataset_id, items)
    except Exception as e:
        return _error_result(e, 'apify_get_dataset_items')


def _run_actor_and_get_dataset_success(actor_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """Return the tool result of `apify_run_actor_and_get_dataset`."""
    return _success_result(
        text=json.dumps(result, indent=2, default=str),
        untrusted_source=f'apify:{actor_id}',
        panel_body=(
            f'[green]Actor run completed with dataset[/green]\n'
            f'Actor: {actor_id}\n'
            f'Run ID: {result["run_id"]}\n'
            f'Status: {result["status"]}\n'
            f'Dataset ID: {result["dataset_id"]}\n'
            f'Items returned: {len(result["items"])}'
        ),
        panel_title='Apify: Run Actor + Dataset',
    )


@tool
def apify_run_actor_and_get_dataset(  # noqa: PLR0917
    actor_id: str,
    run_input: dict[str, Any] | None = None,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
    memory_mbytes: int | None = None,
    build: str | None = None,
    dataset_items_limit: int = DEFAULT_DATASET_ITEMS_LIMIT,
    dataset_items_offset: int = 0,
) -> dict[str, Any]:
    """Run an Apify Actor and fetch its dataset results in one step.

    Convenience tool that combines running an Actor and fetching its default dataset
    items into a single call. Use this when you want both the run metadata and the
    result data without making two separate tool calls.

    Args:
        actor_id: Actor identifier in "username/actor-name" format,
            e.g. "apify/website-content-crawler". Find Actors at https://apify.com/store.
        run_input: JSON-serializable input for the Actor. Each Actor defines its own
            input schema - check the Actor README on Apify Store for required fields.
        timeout_secs: Maximum time in seconds to wait for the Actor run to finish (clamped to 600 max by default).
            Defaults to 300.
        memory_mbytes: Memory allocation in MB for the Actor run, a power of 2 (clamped to 32768 max by default).
            Uses Actor default `memory` value if not set.
        build: Actor build tag or number to run a specific version. Uses latest build if not set.
        dataset_items_limit: Maximum number of dataset items to return (clamped to 1000 max by default).
            Defaults to 100.
        dataset_items_offset: Number of dataset items to skip for pagination. Defaults to 0.

    Returns:
        Dict with status and content containing run metadata (run_id, status, dataset_id,
        started_at, finished_at) plus an "items" array containing the dataset results.
    """
    try:
        _check_dependency()
        client = _tool_client()
        result = client.run_actor_and_get_dataset(
            actor_id=actor_id,
            run_input=run_input,
            timeout_secs=timeout_secs,
            memory_mbytes=memory_mbytes,
            build=build,
            dataset_items_limit=dataset_items_limit,
            dataset_items_offset=dataset_items_offset,
        )
        return _run_actor_and_get_dataset_success(actor_id, result)
    except Exception as e:
        return _error_result(e, 'apify_run_actor_and_get_dataset')


def _run_task_success(task_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """Return the tool result of `apify_run_task`."""
    return _success_result(
        text=json.dumps(result, indent=2, default=str),
        panel_body=(
            f'[green]Task run completed[/green]\n'
            f'Task: {task_id}\n'
            f'Run ID: {result["run_id"]}\n'
            f'Status: {result["status"]}\n'
            f'Dataset ID: {result["dataset_id"]}'
        ),
        panel_title='Apify: Run Task',
    )


@tool
def apify_run_task(
    task_id: str,
    task_input: dict[str, Any] | None = None,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
    memory_mbytes: int | None = None,
) -> dict[str, Any]:
    """Run a saved Apify task and return the run metadata as JSON.

    Tasks are saved Actor configurations with preset inputs, managed in Apify Console.
    Use this when a task has already been configured, so you don't need to specify
    the full Actor input every time. Use apify_run_task_and_get_dataset to also fetch
    the output data in one call.

    Args:
        task_id: Task identifier in "username/task-name" format or a task ID string.
        task_input: Optional JSON-serializable input to override the task's default input fields.
        timeout_secs: Maximum time in seconds to wait for the task run to finish (clamped to 600 max by default).
            Defaults to 300.
        memory_mbytes: Memory allocation in MB for the task run, a power of 2 (clamped to 32768 max by default).
            Uses task default `memory` value if not set.

    Returns:
        Dict with status and content containing run metadata: run_id, status, dataset_id,
        started_at, finished_at.
    """
    try:
        _check_dependency()
        client = _tool_client()
        result = client.run_task(
            task_id=task_id,
            task_input=task_input,
            timeout_secs=timeout_secs,
            memory_mbytes=memory_mbytes,
        )
        return _run_task_success(task_id, result)
    except Exception as e:
        return _error_result(e, 'apify_run_task')


def _run_task_and_get_dataset_success(task_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """Return the tool result of `apify_run_task_and_get_dataset`."""
    return _success_result(
        text=json.dumps(result, indent=2, default=str),
        untrusted_source=f'apify:task/{task_id}',
        panel_body=(
            f'[green]Task run completed with dataset[/green]\n'
            f'Task: {task_id}\n'
            f'Run ID: {result["run_id"]}\n'
            f'Status: {result["status"]}\n'
            f'Dataset ID: {result["dataset_id"]}\n'
            f'Items returned: {len(result["items"])}'
        ),
        panel_title='Apify: Run Task + Dataset',
    )


@tool
def apify_run_task_and_get_dataset(  # noqa: PLR0917
    task_id: str,
    task_input: dict[str, Any] | None = None,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
    memory_mbytes: int | None = None,
    dataset_items_limit: int = DEFAULT_DATASET_ITEMS_LIMIT,
    dataset_items_offset: int = 0,
) -> dict[str, Any]:
    """Run a saved Apify task and fetch its dataset results in one step.

    Convenience tool that combines running a task and fetching its default dataset
    items into a single call. Use this when you want both the run metadata and the
    result data without making two separate tool calls.

    Args:
        task_id: Task identifier in "username/task-name" format or a task ID string.
        task_input: Optional JSON-serializable input to override the task's default input fields.
        timeout_secs: Maximum time in seconds to wait for the task run to finish (clamped to 600 max by default).
            Defaults to 300.
        memory_mbytes: Memory allocation in MB for the task run, a power of 2 (clamped to 32768 max by default).
            Uses task default `memory` value if not set.
        dataset_items_limit: Maximum number of dataset items to return (clamped to 1000 max by default).
            Defaults to 100.
        dataset_items_offset: Number of dataset items to skip for pagination. Defaults to 0.

    Returns:
        Dict with status and content containing run metadata (run_id, status, dataset_id,
        started_at, finished_at) plus an "items" array containing the dataset results.
    """
    try:
        _check_dependency()
        client = _tool_client()
        result = client.run_task_and_get_dataset(
            task_id=task_id,
            task_input=task_input,
            timeout_secs=timeout_secs,
            memory_mbytes=memory_mbytes,
            dataset_items_limit=dataset_items_limit,
            dataset_items_offset=dataset_items_offset,
        )
        return _run_task_and_get_dataset_success(task_id, result)
    except Exception as e:
        return _error_result(e, 'apify_run_task_and_get_dataset')


def _web_fetch_success(result: dict[str, Any]) -> dict[str, Any]:
    """Return the tool result of `apify_web_fetch`."""
    return _success_result(
        text=json.dumps(result, indent=2, default=str),
        untrusted_source=f'apify:{WEB_FETCH_ACTOR}',
        panel_body=(
            f'[green]URL fetched[/green]\n'
            f'URL: {escape(str(result["final_url"]))}\n'
            f'HTTP status: {result["http_status"]}\n'
            f'Title: {escape(str(result["title"]))}'
        ),
        panel_title='Apify: Web Fetch',
    )


@tool
def apify_web_fetch(
    url: str,
    formats: list[WebFetchFormat] | None = None,
    headers: dict[str, str] | None = None,
    wait_ms: int | None = None,
    timeout_secs: int = DEFAULT_WEB_FETCH_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Fetch a single web page and return its content as Markdown, HTML, plain text, links or raw content.

    Uses the Web Fetch Actor (`apify/web-fetch`), which answers in one real-time request and works around bot
    protection on its own. This is the fastest way to read one page. Set wait_ms for pages that load their content
    with JavaScript after the initial load. For multi-page crawls, use apify_run_actor_and_get_dataset with
    "apify/website-content-crawler".

    Args:
        url: The URL to fetch, e.g. "https://example.com". Only http and https URLs are supported.
        formats: Output formats to return. Any of "markdown", "html", "text", "links" (a deduplicated list of the
            page's links) and "raw" (the original bytes, base64-encoded for binary content). Defaults to
            ["markdown"]. Prefer "markdown" or "text" for web pages and documents: "html" and "raw" are much larger.
            Pass ["raw"] for images, archives and other binary content, because the fetch fails when none of the
            requested formats apply.
        headers: Optional HTTP headers to send to the target URL, e.g. {"Accept-Language": "fr-FR"}.
        wait_ms: Optional milliseconds to wait after the page loads, from 1 to 60000. Setting it renders the page
            in a real browser so content loaded later by JavaScript is included, but makes the request slower.
        timeout_secs: Maximum time in seconds to wait for the response (clamped to 600 max by default). Defaults to 180.

    Returns:
        Dict with status and content containing JSON with url, final_url (after redirects), title, http_status
        (the target page's own HTTP status, e.g. 404 for a missing page) and one key per requested format.
        A requested format that does not apply to the page is null, as long as at least one other format applies.
    """
    try:
        _check_dependency()
        client = _tool_client()
        result = client.web_fetch(url=url, formats=formats, headers=headers, wait_ms=wait_ms, timeout_secs=timeout_secs)
        return _web_fetch_success(result)
    except Exception as e:
        return _error_result(e, 'apify_web_fetch')


APIFY_CORE_TOOLS = [
    apify_run_actor,
    apify_get_dataset_items,
    apify_run_actor_and_get_dataset,
    apify_run_task,
    apify_run_task_and_get_dataset,
    apify_web_fetch,
]


# The async bodies of the tools, for `ApifyToolsAsync`. The client methods take the tools' own parameters.
async def _run_actor_async(client: _ApifyToolClientAsync, arguments: dict[str, Any]) -> dict[str, Any]:
    return _run_actor_success(arguments['actor_id'], await client.run_actor(**arguments))


async def _get_dataset_items_async(client: _ApifyToolClientAsync, arguments: dict[str, Any]) -> dict[str, Any]:
    return _get_dataset_items_success(arguments['dataset_id'], await client.get_dataset_items(**arguments))


async def _run_actor_and_get_dataset_async(client: _ApifyToolClientAsync, arguments: dict[str, Any]) -> dict[str, Any]:
    return _run_actor_and_get_dataset_success(
        arguments['actor_id'], await client.run_actor_and_get_dataset(**arguments)
    )


async def _run_task_async(client: _ApifyToolClientAsync, arguments: dict[str, Any]) -> dict[str, Any]:
    return _run_task_success(arguments['task_id'], await client.run_task(**arguments))


async def _run_task_and_get_dataset_async(client: _ApifyToolClientAsync, arguments: dict[str, Any]) -> dict[str, Any]:
    return _run_task_and_get_dataset_success(arguments['task_id'], await client.run_task_and_get_dataset(**arguments))


async def _web_fetch_async(client: _ApifyToolClientAsync, arguments: dict[str, Any]) -> dict[str, Any]:
    return _web_fetch_success(await client.web_fetch(**arguments))


_ASYNC_TOOL_IMPLS: dict[str, _AsyncToolImpl] = {
    'apify_run_actor': _run_actor_async,
    'apify_get_dataset_items': _get_dataset_items_async,
    'apify_run_actor_and_get_dataset': _run_actor_and_get_dataset_async,
    'apify_run_task': _run_task_async,
    'apify_run_task_and_get_dataset': _run_task_and_get_dataset_async,
    'apify_web_fetch': _web_fetch_async,
}
