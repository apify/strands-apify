# Upgrading to 1.0

Version 1.0 has breaking changes from 0.x. This guide covers each one and what to change in your code. For the full
list of changes, see the [changelog](https://github.com/apify/strands-apify/blob/main/CHANGELOG.md).

If you import the tools and presets from `strands_apify`, set `APIFY_TOKEN` in the environment and don't use
`apify_scrape_url`, you only need to check the dependency versions below.

## `apify_scrape_url` is removed

It was deprecated in 0.2.0. Use `apify_web_fetch`, which fetches one page in a single real-time request:

```python
# 0.x
apify_scrape_url(url='https://example.com')

# 1.0
apify_web_fetch(url='https://example.com')  # returns JSON with the page in the "markdown" key
```

`ApifyToolClient.scrape_url` is removed with it. For multi-page crawls, use `apify_website_content_crawler`.

## Import from the package root

The implementation modules are private. Import the tools, presets and `ApifyToolClient` from `strands_apify`:

```python
# 0.x
from strands_apify.core import apify_run_actor
from strands_apify.utils import ApifyToolClient

# 1.0
from strands_apify import ApifyToolClient, apify_run_actor
```

`strands_apify.core`, `strands_apify.utils`, `strands_apify.social_media` and `strands_apify.search_crawling` are gone.

## Dependency versions

The package requires `apify-client>=3.4.0,<4.0.0` and `strands-agents>=1.24.0,<2.0.0`. Strands 1.24.0 is the first
release that exports `ToolProvider`, which `ApifyTools` builds on, so upgrade Strands if you are on an older 1.x. A
future Strands 2.0 needs a new release of this package.

## New: `ApifyTools` and `ApifyToolsAsync`

These are additions, not breaking changes. `ApifyTools` takes the token, a tool selection, `max_total_charge_usd` and
`mark_output_untrusted` as arguments, shares one client across tool calls, and closes it on `agent.cleanup()`.
`ApifyToolsAsync` has the same tools as `async` functions. See the
[README](https://github.com/apify/strands-apify#token-shared-client-and-settings-per-agent).

The module-level tools keep working as before, reading `APIFY_TOKEN` and the `STRANDS_APIFY_*` variables.
