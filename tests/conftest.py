"""Tests marked `data` need open data sets that are not part of the repository (data/SOURCES.md). Without the folder they are skipped and say why."""
import pytest

from edgehold.data import DATA


def pytest_collection_modifyitems(items):
    if not DATA.is_dir():
        for i in items:
            if i.get_closest_marker("data"):
                i.add_marker(pytest.mark.skip(reason=f"no open data in {DATA}: data/SOURCES.md"))
