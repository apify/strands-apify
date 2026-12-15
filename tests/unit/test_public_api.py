"""The public API is what the package root exports. The implementation modules are private."""

import importlib

import pytest

import strands_apify


@pytest.mark.parametrize('module', ['core', 'search_crawling', 'social_media', 'utils'])
def test_implementation_modules_are_private(module: str) -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(f'strands_apify.{module}')


def test_the_root_exports_exactly_the_public_api() -> None:
    public_names = {name for name in dir(strands_apify) if not name.startswith('_')}
    assert public_names == set(strands_apify.__all__)
