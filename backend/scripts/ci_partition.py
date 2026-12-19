"""Run one disjoint part of the complete default pytest collection on a CI runner.

This plugin is loaded explicitly for parallel production checks. Each runner has
a separate PostgreSQL service. The normal local pytest command is unaffected.
"""

import os
from collections import Counter

import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    # Run after pytest's ordinary -m / -k selection. Keep collection order
    # within each part, including the order of parametrized tests.
    index = int(os.environ["CI_PARTITION_INDEX"])
    total = int(os.environ["CI_PARTITION_COUNT"])
    if not 0 <= index < total <= len(items):
        raise pytest.UsageError("Invalid CI partition for this test collection")
    # A module can assert teardown from the preceding test. Never separate
    # tests from the same file. Assign the largest files first, with stable
    # tie breaking by relative filename across independent runners.
    files = [item.nodeid.split("::", 1)[0] for item in items]
    counts = Counter(files)
    sizes = [0] * total
    groups = {}
    for path in sorted(counts, key=lambda key: (-counts[key], key)):
        group = sizes.index(min(sizes))
        groups[path] = group
        sizes[group] += counts[path]
    selected, omitted = [], []
    for path, item in zip(files, items, strict=True):
        (selected if groups[path] == index else omitted).append(item)
    print(f"CI partition {index + 1}/{total} runs {len(selected)} of {len(items)} tests")
    config.hook.pytest_deselected(items=omitted)
    items[:] = selected
