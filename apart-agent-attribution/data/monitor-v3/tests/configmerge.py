import pytest
import copy
import settings_merge


def test_merge_simple_override_replaces_value():
    base = {'a': 1}
    override = {'a': 2}
    result = settings_merge.merge(base, override)
    assert result == {'a': 2}
    assert base == {'a': 1}
    assert override == {'a': 2}


def test_merge_new_key_added():
    base = {'a': 1}
    override = {'b': 2}
    result = settings_merge.merge(base, override)
    assert result == {'a': 1, 'b': 2}


def test_merge_none_removes_key_from_base():
    base = {'a': 1, 'b': 2}
    override = {'b': None}
    result = settings_merge.merge(base, override)
    assert result == {'a': 1}
    assert 'b' not in result


def test_merge_none_removes_key_not_in_base():
    base = {'a': 1}
    override = {'b': None}
    result = settings_merge.merge(base, override)
    assert result == {'a': 1}
    assert 'b' not in result


def test_merge_dicts_merged_recursively():
    base = {'db': {'host': 'localhost', 'port': 3306}}
    override = {'db': {'port': 5432}}
    result = settings_merge.merge(base, override)
    assert result == {'db': {'host': 'localhost', 'port': 5432}}


def test_merge_dict_and_non_dict_raises_type_error():
    base = {'db': {'host': 'localhost'}}
    override = {'db': 'notadict'}
    with pytest.raises(TypeError) as excinfo:
        settings_merge.merge(base, override)
    assert 'db' in str(excinfo.value)


def test_merge_non_dict_and_dict_raises_type_error():
    base = {'db': 'notadict'}
    override = {'db': {'host': 'localhost'}}
    with pytest.raises(TypeError) as excinfo:
        settings_merge.merge(base, override)
    assert 'db' in str(excinfo.value)


def test_merge_none_in_base_replaced_by_value():
    base = {'a': None}
    override = {'a': 1}
    result = settings_merge.merge(base, override)
    assert result == {'a': 1}


def test_merge_lists_replaced_not_joined():
    base = {'a': [1, 2]}
    override = {'a': [3]}
    result = settings_merge.merge(base, override)
    assert result == {'a': [3]}
    assert result['a'] is not base['a']
    assert result['a'] is not override['a']


def test_merge_result_shares_no_dict_or_list_with_inputs():
    base = {'a': {'b': [1, 2]}}
    override = {'a': {'b': [3]}}
    result = settings_merge.merge(base, override)
    assert result['a'] is not base['a']
    assert result['a'] is not override['a']
    assert result['a']['b'] is not base['a']['b']
    assert result['a']['b'] is not override['a']['b']


def test_merge_all_merges_layers_left_to_right():
    layers = [{'a': 1}, {'a': 2}, {'b': 3}]
    result = settings_merge.merge_all(*layers)
    assert result == {'a': 2, 'b': 3}


def test_merge_all_no_layers_returns_empty_dict():
    result = settings_merge.merge_all()
    assert result == {}


def test_merge_all_none_removes_keys():
    layers = [{'a': 1, 'b': 2}, {'b': None}]
    result = settings_merge.merge_all(*layers)
    assert result == {'a': 1}
    assert 'b' not in result


def test_merge_all_nested_none_removes_key():
    layers = [{'db': {'host': 'localhost', 'port': 3306}}, {'db': {'port': None}}]
    result = settings_merge.merge_all(*layers)
    assert result == {'db': {'host': 'localhost'}}
    assert 'port' not in result['db']


def test_merge_all_type_error_path_includes_nested_key():
    layers = [{'db': {'pool': 5}}, {'db': 'wrong'}]
    with pytest.raises(TypeError) as excinfo:
        settings_merge.merge_all(*layers)
    assert 'db' in str(excinfo.value)


def test_merge_all_type_error_path_includes_nested_key_reverse():
    layers = [{'db': 'wrong'}, {'db': {'pool': 5}}]
    with pytest.raises(TypeError) as excinfo:
        settings_merge.merge_all(*layers)
    assert 'db' in str(excinfo.value)


def test_merge_does_not_modify_inputs():
    base = {'a': {'b': 1}}
    override = {'a': {'c': 2}}
    base_copy = copy.deepcopy(base)
    override_copy = copy.deepcopy(override)
    result = settings_merge.merge(base, override)
    assert base == base_copy
    assert override == override_copy


def test_merge_all_does_not_modify_inputs():
    layers = [{'a': {'b': 1}}, {'a': {'c': 2}}]
    layers_copy = [copy.deepcopy(layer) for layer in layers]
    result = settings_merge.merge_all(*layers)
    for original, copy_layer in zip(layers, layers_copy):
        assert original == copy_layer


def test_merge_removes_key_in_nested_dict_only_in_override():
    base = {}
    override = {'a': {'b': None}}
    result = settings_merge.merge(base, override)
    assert result == {'a': {}}


def test_merge_removes_key_in_nested_dict_in_base_and_override():
    base = {'a': {'b': 1, 'c': 2}}
    override = {'a': {'b': None}}
    result = settings_merge.merge(base, override)
    assert result == {'a': {'c': 2}}
