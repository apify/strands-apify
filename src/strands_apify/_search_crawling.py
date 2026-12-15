"""Apify search and web crawling tools for Strands Agents.

Available Tools:
---------------
- apify_google_search_scraper: Search Google and return structured results
- apify_google_places_scraper: Search Google Maps for places and businesses
- apify_youtube_scraper: Scrape YouTube videos, channels, or search results
- apify_website_content_crawler: Multi-page website crawl with markdown extraction
- apify_ecommerce_scraper: Scrape product data from e-commerce sites
"""

import json
from typing import Any

from strands import tool

from ._utils import (
    DEFAULT_TIMEOUT_SECS,
    WEBSITE_CONTENT_CRAWLER,
    _ActorJob,
    _async_actor_job_tool,
    _AsyncToolImpl,
    _check_dependency,
    _clamp_depth,
    _clamp_items,
    _error_result,
    _run_actor_job,
    _success_result,
    _tool_client,
    _validate_non_negative,
    _validate_url,
    _validate_urls,
)

GOOGLE_SEARCH_SCRAPER_ID = 'apify/google-search-scraper'
GOOGLE_PLACES_SCRAPER_ID = 'compass/crawler-google-places'
YOUTUBE_SCRAPER_ID = 'streamers/youtube-scraper'
ECOMMERCE_SCRAPER_ID = 'apify/e-commerce-scraping-tool'
DEFAULT_SEARCH_RESULTS_LIMIT = 20

VALID_ECOMMERCE_URL_TYPES = ('product', 'listing')


def _search_crawl_success(job: _ActorJob, result: dict[str, Any]) -> dict[str, Any]:
    """Return the tool result of a finished search or crawling run."""
    return _success_result(
        text=json.dumps(result, indent=2, default=str),
        untrusted_source=f'apify:{job.actor_id}',
        panel_body=(
            f'[green]{job.actor_name} completed[/green]\n'
            f'Run ID: {result["run_id"]}\n'
            f'Items returned: {len(result["items"])}'
        ),
        panel_title=f'Apify: {job.actor_name}',
    )


def _google_search_scraper_job(
    *,
    search_query: str,
    results_limit: int,
    country_code: str | None,
    language_code: str | None,
    timeout_secs: int,
) -> _ActorJob:
    results_limit = _clamp_items(results_limit)
    max_pages = max(1, (results_limit + 9) // 10)
    run_input: dict[str, Any] = {
        'queries': search_query,
        'maxPagesPerQuery': max_pages,
    }
    if country_code is not None:
        run_input['countryCode'] = country_code
    if language_code is not None:
        run_input['languageCode'] = language_code
    return _ActorJob(
        actor_name='Google Search Scraper',
        run_input=run_input,
        actor_id=GOOGLE_SEARCH_SCRAPER_ID,
        timeout_secs=timeout_secs,
        results_limit=results_limit,
    )


@tool
def apify_google_search_scraper(
    search_query: str,
    results_limit: int = 10,
    country_code: str | None = None,
    language_code: str | None = None,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Search Google and return structured search results.

    Uses the Google Search Scraper Actor to perform a Google search and return
    organic results, ads, People Also Ask, and related queries in a structured format.

    Args:
        search_query: The search query string, e.g. "best AI frameworks 2025".
            Supports advanced Google operators like "site:example.com" or "AI OR ML".
        results_limit: Maximum number of results to return (clamped to 1000 max by default). Google returns ~10 results
            per page, so requesting more triggers additional page scraping. Defaults to 10.
        country_code: Two-letter country code for localized results, e.g. "us", "de".
        language_code: Two-letter language code for the interface, e.g. "en", "de".
        timeout_secs: Maximum time in seconds to wait for the run to finish (clamped to 600 max by default).
            Defaults to 300.

    Returns:
        Dict with status and content containing structured Google search results including
        organic results, ads, and People Also Ask data.
    """
    try:
        _check_dependency()
        job = _google_search_scraper_job(
            search_query=search_query,
            results_limit=results_limit,
            country_code=country_code,
            language_code=language_code,
            timeout_secs=timeout_secs,
        )
        return _search_crawl_success(job, _run_actor_job(_tool_client(), job))
    except Exception as e:
        return _error_result(e, 'apify_google_search_scraper')


def _google_places_scraper_job(
    *,
    search_query: str,
    results_limit: int,
    language: str | None,
    include_reviews: bool,
    max_reviews: int,
    timeout_secs: int,
) -> _ActorJob:
    results_limit = _clamp_items(results_limit)
    max_reviews = _clamp_items(max_reviews)
    run_input: dict[str, Any] = {
        'searchStringsArray': [search_query],
        'maxCrawledPlacesPerSearch': results_limit,
        'maxReviews': max_reviews if include_reviews else 0,
    }
    if language is not None:
        run_input['language'] = language
    return _ActorJob(
        actor_name='Google Places Scraper',
        run_input=run_input,
        actor_id=GOOGLE_PLACES_SCRAPER_ID,
        timeout_secs=timeout_secs,
        results_limit=results_limit,
    )


@tool
def apify_google_places_scraper(  # noqa: PLR0917
    search_query: str,
    results_limit: int = DEFAULT_SEARCH_RESULTS_LIMIT,
    language: str | None = None,
    include_reviews: bool = False,  # noqa: FBT001, FBT002
    max_reviews: int = 5,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Search Google Maps for businesses and places, optionally including reviews.

    Uses the Google Maps Scraper Actor to find places matching a search query
    and return structured data including name, address, rating, phone, and website.

    Args:
        search_query: Search query for Google Maps, e.g. "restaurants in Prague".
        results_limit: Maximum number of places to return (clamped to 1000 max by default). Defaults to 20.
        language: Language for results, e.g. "en", "de". Defaults to English.
        include_reviews: Whether to include user reviews for each place. Defaults to False.
        max_reviews: Maximum reviews per place when include_reviews is True (clamped to 1000 max by default).
            Defaults to 5.
        timeout_secs: Maximum time in seconds to wait for the run to finish (clamped to 600 max by default).
            Defaults to 300.

    Returns:
        Dict with status and content containing structured Google Maps place data.
    """
    try:
        _check_dependency()
        job = _google_places_scraper_job(
            search_query=search_query,
            results_limit=results_limit,
            language=language,
            include_reviews=include_reviews,
            max_reviews=max_reviews,
            timeout_secs=timeout_secs,
        )
        return _search_crawl_success(job, _run_actor_job(_tool_client(), job))
    except Exception as e:
        return _error_result(e, 'apify_google_places_scraper')


def _youtube_scraper_job(
    *,
    search_query: str | None,
    urls: list[str] | None,
    results_limit: int,
    timeout_secs: int,
) -> _ActorJob:
    results_limit = _clamp_items(results_limit)
    if not search_query and not urls:
        raise ValueError("At least one of 'search_query' or 'urls' must be provided.")
    if urls is not None:
        _validate_urls(urls, 'urls')
    run_input: dict[str, Any] = {
        'maxResults': results_limit,
    }
    if search_query is not None:
        run_input['searchQueries'] = [search_query]
    if urls is not None:
        run_input['startUrls'] = [{'url': u} for u in urls]
    return _ActorJob(
        actor_name='YouTube Scraper',
        run_input=run_input,
        actor_id=YOUTUBE_SCRAPER_ID,
        timeout_secs=timeout_secs,
        results_limit=results_limit,
    )


@tool
def apify_youtube_scraper(
    search_query: str | None = None,
    urls: list[str] | None = None,
    results_limit: int = DEFAULT_SEARCH_RESULTS_LIMIT,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Scrape YouTube videos, channels, or search results.

    Uses the YouTube Scraper Actor to search YouTube or scrape specific video/channel
    URLs. Provide either a search query, specific URLs, or both.

    Args:
        search_query: YouTube search query, e.g. "python tutorial".
        urls: Specific YouTube video or channel URLs to scrape.
        results_limit: Maximum number of results to return (clamped to 1000 max by default). Defaults to 20.
        timeout_secs: Maximum time in seconds to wait for the run to finish (clamped to 600 max by default).
            Defaults to 300.

    Returns:
        Dict with status and content containing structured YouTube video/channel data.
    """
    try:
        _check_dependency()
        job = _youtube_scraper_job(
            search_query=search_query,
            urls=urls,
            results_limit=results_limit,
            timeout_secs=timeout_secs,
        )
        return _search_crawl_success(job, _run_actor_job(_tool_client(), job))
    except Exception as e:
        return _error_result(e, 'apify_youtube_scraper')


def _website_content_crawler_job(
    *,
    start_url: str,
    max_pages: int,
    max_depth: int,
    timeout_secs: int,
) -> _ActorJob:
    _validate_non_negative(max_depth, 'max_depth')
    max_pages = _clamp_items(max_pages)
    max_depth = _clamp_depth(max_depth)
    _validate_url(start_url)
    run_input: dict[str, Any] = {
        'startUrls': [{'url': start_url}],
        'maxCrawlPages': max_pages,
        'maxCrawlDepth': max_depth,
        'proxyConfiguration': {'useApifyProxy': True},
    }
    return _ActorJob(
        actor_name='Website Content Crawler',
        run_input=run_input,
        actor_id=WEBSITE_CONTENT_CRAWLER,
        timeout_secs=timeout_secs,
        results_limit=max_pages,
    )


@tool
def apify_website_content_crawler(
    start_url: str,
    max_pages: int = 10,
    max_depth: int = 2,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Crawl a website and extract content from multiple pages.

    Uses the Website Content Crawler Actor to perform a multi-page crawl starting
    from the given URL. Returns page content as markdown. To read a single page,
    use apify_web_fetch instead.

    Args:
        start_url: The starting URL to crawl, e.g. "https://docs.example.com".
        max_pages: Maximum number of pages to crawl (clamped to 1000 max by default). Defaults to 10.
        max_depth: Maximum crawl depth from the start URL (clamped to 5 max by default). Defaults to 2.
        timeout_secs: Maximum time in seconds to wait for the run to finish (clamped to 600 max by default).
            Defaults to 300.

    Returns:
        Dict with status and content containing crawled page data with markdown content.
    """
    try:
        _check_dependency()
        job = _website_content_crawler_job(
            start_url=start_url,
            max_pages=max_pages,
            max_depth=max_depth,
            timeout_secs=timeout_secs,
        )
        return _search_crawl_success(job, _run_actor_job(_tool_client(), job))
    except Exception as e:
        return _error_result(e, 'apify_website_content_crawler')


def _ecommerce_scraper_job(
    *,
    url: str,
    url_type: str,
    results_limit: int,
    timeout_secs: int,
) -> _ActorJob:
    results_limit = _clamp_items(results_limit)
    _validate_url(url)
    if url_type not in VALID_ECOMMERCE_URL_TYPES:
        raise ValueError(f"Invalid url_type '{url_type}'. Must be one of: {', '.join(VALID_ECOMMERCE_URL_TYPES)}.")
    url_field = 'listingUrls' if url_type == 'listing' else 'detailsUrls'
    run_input: dict[str, Any] = {
        url_field: [{'url': url}],
        'maxProductResults': results_limit,
    }
    return _ActorJob(
        actor_name='E-commerce Scraper',
        run_input=run_input,
        actor_id=ECOMMERCE_SCRAPER_ID,
        timeout_secs=timeout_secs,
        results_limit=results_limit,
    )


@tool
def apify_ecommerce_scraper(
    url: str,
    url_type: str = 'product',
    results_limit: int = DEFAULT_SEARCH_RESULTS_LIMIT,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Scrape product data from e-commerce websites.

    Uses the E-commerce Scraping Tool Actor to extract structured product data
    (title, price, description, images, etc.) from supported e-commerce platforms
    including Amazon, eBay, Walmart, and others. The Actor auto-detects the site.

    Args:
        url: The URL to scrape.
        url_type: Type of URL being scraped. Use "product" (default) for a direct product
            detail page, or "listing" for a category page or search results page containing
            multiple products.
        results_limit: Maximum number of products to return (clamped to 1000 max by default). Defaults to 20.
        timeout_secs: Maximum time in seconds to wait for the run to finish (clamped to 600 max by default).
            Defaults to 300.

    Returns:
        Dict with status and content containing structured product data.
    """
    try:
        _check_dependency()
        job = _ecommerce_scraper_job(
            url=url,
            url_type=url_type,
            results_limit=results_limit,
            timeout_secs=timeout_secs,
        )
        return _search_crawl_success(job, _run_actor_job(_tool_client(), job))
    except Exception as e:
        return _error_result(e, 'apify_ecommerce_scraper')


APIFY_SEARCH_TOOLS = [
    apify_google_search_scraper,
    apify_google_places_scraper,
    apify_youtube_scraper,
    apify_website_content_crawler,
    apify_ecommerce_scraper,
]

# The async bodies of the tools, for `ApifyToolsAsync`.
_ASYNC_TOOL_IMPLS: dict[str, _AsyncToolImpl] = {
    'apify_google_search_scraper': _async_actor_job_tool(_google_search_scraper_job, _search_crawl_success),
    'apify_google_places_scraper': _async_actor_job_tool(_google_places_scraper_job, _search_crawl_success),
    'apify_youtube_scraper': _async_actor_job_tool(_youtube_scraper_job, _search_crawl_success),
    'apify_website_content_crawler': _async_actor_job_tool(_website_content_crawler_job, _search_crawl_success),
    'apify_ecommerce_scraper': _async_actor_job_tool(_ecommerce_scraper_job, _search_crawl_success),
}
