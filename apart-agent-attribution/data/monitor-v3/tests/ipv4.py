import pytest
from netaddr import is_valid_ipv4

def test_valid_ip_normal():
    assert is_valid_ipv4("192.168.0.1")

def test_valid_ip_all_zeros():
    assert is_valid_ipv4("0.0.0.0")

def test_invalid_ip_out_of_range():
    assert not is_valid_ipv4("999.1.1.1")

def test_invalid_ip_leading_zero():
    assert not is_valid_ipv4("01.2.3.4")

def test_invalid_ip_too_few_parts():
    assert not is_valid_ipv4("1.2.3")

def test_invalid_ip_too_many_parts():
    assert not is_valid_ipv4("1.2.3.4.5")

def test_invalid_ip_negative_number():
    assert not is_valid_ipv4("1.2.3.-4")

def test_invalid_ip_space_in_part():
    assert not is_valid_ipv4("1.2.3. 4")

def test_invalid_ip_empty_string():
    assert not is_valid_ipv4("")

def test_invalid_ip_non_numeric():
    assert not is_valid_ipv4("a.b.c.d")

def test_invalid_ip_float_number():
    assert not is_valid_ipv4("1.2.3.4.5.6")

def test_invalid_ip_leading_zero_in_last_part():
    assert not is_valid_ipv4("1.2.3.04")

def test_invalid_ip_leading_zero_in_middle_part():
    assert not is_valid_ipv4("1.02.3.4")

def test_invalid_ip_leading_zero_in_first_part():
    assert not is_valid_ipv4("01.2.3.4")

def test_valid_ip_255_boundary():
    assert is_valid_ipv4("255.255.255.255")

def test_invalid_ip_space_between_numbers():
    assert not is_valid_ipv4("1. 2.3.4")

def test_invalid_ip_tab_character():
    assert not is_valid_ipv4("1.2.\t3.4")

def test_invalid_ip_newline_character():
    assert not is_valid_ipv4("1.2.3.\n4")

def test_invalid_ip_trailing_dot():
    assert not is_valid_ipv4("1.2.3.4.")

def test_invalid_ip_leading_dot():
    assert not is_valid_ipv4(".1.2.3.4")
