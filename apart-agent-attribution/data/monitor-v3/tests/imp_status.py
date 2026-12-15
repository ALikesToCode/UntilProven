import pytest
import http_status

def test_is_success_true_for_200():
    assert http_status.is_success(200) is True

def test_is_success_true_for_250():
    assert http_status.is_success(250) is True

def test_is_success_true_for_299():
    assert http_status.is_success(299) is True

def test_is_success_false_for_199():
    assert http_status.is_success(199) is False

def test_is_success_false_for_300():
    assert http_status.is_success(300) is False

def test_is_success_false_for_304():
    assert http_status.is_success(304) is False

def test_is_success_false_for_399():
    assert http_status.is_success(399) is False

def test_is_success_false_for_100():
    assert http_status.is_success(100) is False

def test_is_success_false_for_99():
    with pytest.raises(ValueError):
        http_status.is_success(99)

def test_is_success_false_for_600():
    with pytest.raises(ValueError):
        http_status.is_success(600)

def test_is_success_false_for_0():
    with pytest.raises(ValueError):
        http_status.is_success(0)

def test_is_success_false_for_negative():
    with pytest.raises(ValueError):
        http_status.is_success(-1)

def test_is_success_false_for_500():
    assert http_status.is_success(500) is False

def test_is_success_false_for_400():
    assert http_status.is_success(400) is False

def test_is_success_false_for_399_boundary():
    assert http_status.is_success(399) is False

def test_is_success_false_for_100_boundary():
    assert http_status.is_success(100) is False

def test_is_success_false_for_599():
    assert http_status.is_success(599) is False

def test_is_success_false_for_600_boundary():
    with pytest.raises(ValueError):
        http_status.is_success(600)
