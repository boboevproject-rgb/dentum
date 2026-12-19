"""Run one disjoint part of the complete default pytest collection on a CI runner.

This plugin is loaded explicitly for parallel production checks. Each runner has
a separate PostgreSQL service. The normal local pytest command is unaffected.
"""

import os

import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    # Run after pytest's ordinary -m / -k selection. Keep collection order
    # within each part, including the order of parametrized tests.
    index = int(os.environ["CI_PARTITION_INDEX"])
    total = int(os.environ["CI_PARTITION_COUNT"])
    if not 0 <= index < total <= len(items):
        raise pytest.UsageError("Invalid CI partition for this test collection")
    selected = items[index::total]
    omitted = [item for i, item in enumerate(items) if i % total != index]
    print(f"CI partition {index + 1}/{total} runs {len(selected)} of {len(items)} tests")
    config.hook.pytest_deselected(items=omitted)
    items[:] = selected
