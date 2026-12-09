# Coding guidelines

This file provides guidance to programming agents when working with code in this repository.

Apify tools for the [Strands Agents SDK](https://strandsagents.com/), published on PyPI as `strands-apify` (module
`strands_apify`). The public API is what `src/strands_apify/__init__.py` exports: the tools in `_core.py`,
`_social_media.py` and `_search_crawling.py`, the `APIFY_*_TOOLS` presets, `ApifyToolClient` from `_utils.py`, and
`ApifyTools` and `ApifyToolsAsync` from `_apify_tools.py`. The modules are private: users import only from
`strands_apify`, and `tests/unit/test_public_api.py` checks that the root exports exactly `__all__`.

Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, tasks, PR conventions and releases. It applies to agents too.

@CONTRIBUTING.md

## Components

- Every tool is a module-level `@tool` function in `_core.py`, `_social_media.py` or `_search_crawling.py`, exported
  from `__init__.py` and listed in its `APIFY_*_TOOLS` preset.
- Tools never raise. They return `_success_result(...)` or `_error_result(...)` from `_utils.py`, i.e.
  `{"status": "success" | "error", "content": [{"text": ...}]}`.
- The docstring `Args:` block is the LLM-facing parameter description. Keep it accurate when changing a signature.
- Strands builds the tool spec from the annotations at runtime, so imports used in `@tool` signatures stay outside
  `TYPE_CHECKING` blocks.
- Numeric values the LLM supplies go through the `_clamp_*` helpers in `_utils.py`. A clamped parameter's description
  states its ceiling as `(clamped to N max by default)`, which `tests/unit/test_clamp_descriptions.py` checks.
- Settings the LLM must not change, like the charge limit (`STRANDS_APIFY_MAX_TOTAL_CHARGE_USD`), are environment
  variables read by `_utils.py`, never tool parameters. Every Actor and task `.call()` passes `max_total_charge_usd`
  from `_actor_call_kwargs` / `_task_call_kwargs`: the `ApifyTools` argument when set, else `_charge_limit()`.
- A tool that returns third-party content passes `untrusted_source` to `_success_result`: `apify:<actor id>`,
  `apify:task/<id>` or `apify:dataset/<id>`. The text is then wrapped in untrusted content markers with a random id
  per call, unless `STRANDS_APIFY_MARK_OUTPUT_UNTRUSTED=0`.
- API access goes through `ApifyToolClient`. It reads `APIFY_TOKEN`, sends the
  `x-apify-integration-platform: strands-agents` tracking header and adds `Origin/strands` to the `User-Agent` through
  apify-client's `user_agent_suffix`. Keep all three.
- Tools get their client from `_tool_client()`, never `ApifyToolClient()` directly. `ApifyTools` (`_apify_tools.py`)
  wraps the module-level tools and sets `_tool_context` around each call, so its tools use its token, its one shared
  client and its settings. Without that context the tools build a client from the environment on every call.
- `ApifyTools` constructor arguments override the matching environment variables; unset, the variables apply.
- `ApifyToolsAsync` has the same tools as `async` functions on `_ApifyToolClientAsync`. Each module maps its tools to
  their async bodies in `_ASYNC_TOOL_IMPLS`, so a new tool needs an entry there too. A wrapped-Actor tool gets it from
  its `_<tool>_job` builder and renderer via `_async_actor_job_tool`. Keep validation, call arguments and result
  parsing in the shared functions, so the sync and async tools differ only in the I/O;
  `tests/unit/test_apify_tools_async.py` checks that both call the platform the same way and return the same result.
- Apify Console links to the API token page (`console.apify.com/settings/integrations`) carry
  `?utm_source=strands-agents&utm_medium=integrations`. Other links, including sign-up, stay without UTM.

## apify-client

- `.call()` returns a pydantic `Run` model. Read snake_case attributes (`run.default_dataset_id`), never dict keys.
- `Run` is importable only from the private `apify_client._models`. Import it under `TYPE_CHECKING` in `src/`.
- The public `timeout_secs: int` tool parameter is passed to `.call()` as `run_timeout=timedelta(seconds=...)`.
- Test fixtures must validate into a real `Run` (`Run.model_validate`), not a dict or `MagicMock`, so dict-style access
  fails in tests. The fixture must stay valid on the lowest `apify-client` that `pyproject.toml` allows.

## Tests

New or changed tools need tests for: happy path, missing `APIFY_TOKEN`, missing `apify-client`, Actor failure and at
least one input-validation failure. Unit tests live in `tests/unit` and mock `ApifyClient` at the boundary (see
`tests/unit/conftest.py`).

Integration tests in `tests/integration` call the real Apify API with the `APIFY_TOKEN` token and skip without it. Keep
Actor runs few and small.

## Conventions

- Run `uv run poe check-code` before finishing a change.
- Use single quotes and follow the Google docstring convention. Docstrings use single backticks for code (`name`),
  never reStructuredText double backticks.
- Wrap docstrings and comments at 120 characters, the ruff `line-length`.
- Don't name library versions in docstrings or comments ("in apify-client 3.x ..."). Describe the current behavior.
- Comment only what the code can't say: a constraint, a workaround, a non-obvious why.
- Commits and PR titles follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`,
  `chore:`; `!` for breaking changes). CI enforces it.
- Never edit `version` in `pyproject.toml` or `CHANGELOG.md` by hand, and never create tags. The release workflow does
  all three.
