import pytest
import buildorder


def test_simple_order_no_deps():
    deps = {'a': [], 'b': []}
    result = buildorder.build_order(deps)
    assert result == ['a', 'b'] or result == ['b', 'a']
    assert sorted(result) == ['a', 'b']


def test_simple_order_with_deps():
    deps = {'a': [], 'b': ['a']}
    result = buildorder.build_order(deps)
    assert result == ['a', 'b']


def test_order_with_multiple_deps():
    deps = {'a': [], 'b': ['a'], 'c': ['a', 'b']}
    result = buildorder.build_order(deps)
    assert result.index('a') < result.index('b') < result.index('c')


def test_order_includes_dependencies_only():
    deps = {'c': ['b'], 'b': ['a']}
    result = buildorder.build_order(deps)
    assert set(result) == {'a', 'b', 'c'}
    assert result.index('a') < result.index('b') < result.index('c')


def test_order_sorted_when_multiple_ready():
    deps = {'b': [], 'a': [], 'c': ['b']}
    result = buildorder.build_order(deps)
    assert result == ['a', 'b', 'c']


def test_dependencies_as_tuple():
    deps = {'b': (), 'a': (), 'c': ('b',)}
    result = buildorder.build_order(deps)
    assert result == ['a', 'b', 'c']


def test_dependencies_as_set():
    deps = {'b': set(), 'a': set(), 'c': {'b'}}
    result = buildorder.build_order(deps)
    assert result == ['a', 'b', 'c']


def test_duplicate_dependencies_count_once():
    deps = {'a': [], 'b': ['a', 'a'], 'c': ['b']}
    result = buildorder.build_order(deps)
    assert result == ['a', 'b', 'c']


def test_cycle_simple():
    deps = {'a': ['a']}
    with pytest.raises(buildorder.CycleError) as excinfo:
        buildorder.build_order(deps)
    err = excinfo.value
    assert isinstance(err, ValueError)
    assert hasattr(err, 'nodes')
    assert err.nodes == ['a']


def test_cycle_two_nodes():
    deps = {'a': ['b'], 'b': ['a']}
    with pytest.raises(buildorder.CycleError) as excinfo:
        buildorder.build_order(deps)
    err = excinfo.value
    assert set(err.nodes) == {'a', 'b'}


def test_cycle_with_dependent_nodes():
    deps = {'a': ['b'], 'b': ['c'], 'c': ['b'], 'd': ['a']}
    with pytest.raises(buildorder.CycleError) as excinfo:
        buildorder.build_order(deps)
    err = excinfo.value
    # cycle is b,c and a,d depend on cycle b,c
    assert set(err.nodes) == {'a', 'b', 'c', 'd'}


def test_deps_not_modified():
    deps = {'a': ['b'], 'b': []}
    deps_copy = {k: list(v) for k, v in deps.items()}
    buildorder.build_order(deps)
    assert deps == deps_copy


def test_values_not_modified():
    deps = {'a': ['b', 'b'], 'b': []}
    deps_copy = {k: list(v) for k, v in deps.items()}
    buildorder.build_order(deps)
    assert deps == deps_copy


def test_empty_deps():
    deps = {}
    result = buildorder.build_order(deps)
    assert result == []


def test_single_target_no_deps():
    deps = {'a': []}
    result = buildorder.build_order(deps)
    assert result == ['a']


def test_target_depends_on_missing_target():
    deps = {'a': ['b']}
    result = buildorder.build_order(deps)
    assert set(result) == {'a', 'b'}
    assert result.index('b') < result.index('a')


def test_nodes_attribute_sorted():
    deps = {'a': ['b'], 'b': ['a'], 'c': ['b']}
    with pytest.raises(buildorder.CycleError) as excinfo:
        buildorder.build_order(deps)
    err = excinfo.value
    assert err.nodes == sorted(err.nodes)


def test_original_lists_not_cleared():
    deps = {'a': ['b'], 'b': []}
    deps_copy = {k: list(v) for k, v in deps.items()}
    buildorder.build_order(deps)
    for k in deps:
        assert isinstance(deps[k], (list, tuple, set))
        assert deps[k] == deps_copy[k] or set(deps[k]) == set(deps_copy[k])
