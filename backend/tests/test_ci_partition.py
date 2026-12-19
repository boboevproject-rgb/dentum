"""Production test jobs must cover each selected case once and preserve file order."""

from types import SimpleNamespace

import pytest

from scripts.ci_partition import pytest_collection_modifyitems


def test_parallel_test_jobs_have_complete_disjoint_coverage(monkeypatch):
    sizes = (21, 15, 9, 8, 7, 5, 4, 3, 2, 2, 1, 1, 1, 1)
    cases = [
        SimpleNamespace(nodeid=f"tests/test_{module}.py::test_a[{index}]")
        for module, count in enumerate(sizes)
        for index in range(count)
    ]
    monkeypatch.setenv("CI_PARTITION_COUNT", "6")
    assignments = {}
    combined = []
    for index in range(6):
        monkeypatch.setenv("CI_PARTITION_INDEX", str(index))
        omitted = []
        hook = SimpleNamespace(pytest_deselected=lambda items: omitted.extend(items))
        part = cases.copy()
        pytest_collection_modifyitems(SimpleNamespace(hook=hook), part)
        assert part and part == [case for case in cases if case not in omitted]
        for item in part:
            path = item.nodeid.split("::")[0]
            assert assignments.setdefault(path, index) == index
            combined.append(item.nodeid)
    assert sorted(combined) == sorted(item.nodeid for item in cases)


def test_invalid_partition_stops_the_run(monkeypatch):
    monkeypatch.setenv("CI_PARTITION_COUNT", "1")
    monkeypatch.setenv("CI_PARTITION_INDEX", "1")
    with pytest.raises(pytest.UsageError):
        pytest_collection_modifyitems(None, [None])
