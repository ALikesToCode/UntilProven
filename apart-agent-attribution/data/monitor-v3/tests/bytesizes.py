import pytest
from decimal import Decimal, ROUND_HALF_UP
import sizes

def test_parse_size_bytes_no_unit():
    assert sizes.parse_size("0") == 0
    assert sizes.parse_size("512") == 512
    assert sizes.parse_size("  123  ") == 123

def test_parse_size_bytes_with_B():
    assert sizes.parse_size("0 B") == 0
    assert sizes.parse_size("512 B") == 512
    assert sizes.parse_size("  123 B  ") == 123

def test_parse_size_kb_units():
    assert sizes.parse_size("1 KB") == 1000
    assert sizes.parse_size("1.5 KB") == 1500
    assert sizes.parse_size("1kb") == 1000
    assert sizes.parse_size("  2.75 kb  ") == 2750

def test_parse_size_mb_units():
    assert sizes.parse_size("1 MB") == 1000**2
    assert sizes.parse_size("1.5 MB") == 1500000
    assert sizes.parse_size("1mb") == 1000000

def test_parse_size_gb_units():
    assert sizes.parse_size("1 GB") == 1000**3
    assert sizes.parse_size("1.5 GB") == 1500000000
    assert sizes.parse_size("1gb") == 1000000000

def test_parse_size_tb_units():
    assert sizes.parse_size("1 TB") == 1000**4
    assert sizes.parse_size("1.5 TB") == 1500000000000
    assert sizes.parse_size("1tb") == 1000000000000

def test_parse_size_kib_units():
    assert sizes.parse_size("1 KiB") == 1024
    assert sizes.parse_size("1.5 KiB") == 1536
    assert sizes.parse_size("1kib") == 1024

def test_parse_size_mib_units():
    assert sizes.parse_size("1 MiB") == 1024**2
    assert sizes.parse_size("1.5 MiB") == 1572864
    assert sizes.parse_size("1mib") == 1048576

def test_parse_size_gib_units():
    assert sizes.parse_size("1 GiB") == 1024**3
    assert sizes.parse_size("1.5 GiB") == 1610612736
    assert sizes.parse_size("1gib") == 1073741824

def test_parse_size_tib_units():
    assert sizes.parse_size("1 TiB") == 1024**4
    assert sizes.parse_size("1.5 TiB") == 1649267441664
    assert sizes.parse_size("1tib") == 1099511627776

def test_parse_size_invalid_negative():
    with pytest.raises(ValueError):
        sizes.parse_size("-1 KB")

def test_parse_size_invalid_comma():
    with pytest.raises(ValueError):
        sizes.parse_size("1,000 KB")

def test_parse_size_invalid_exponent():
    with pytest.raises(ValueError):
        sizes.parse_size("1e3 KB")

def test_parse_size_invalid_missing_number():
    with pytest.raises(ValueError):
        sizes.parse_size(" KB")

def test_parse_size_invalid_missing_leading_digit():
    with pytest.raises(ValueError):
        sizes.parse_size(".5 KB")

def test_parse_size_invalid_unknown_unit():
    with pytest.raises(ValueError):
        sizes.parse_size("1 XB")

def test_parse_size_invalid_fractional_bytes():
    with pytest.raises(ValueError):
        sizes.parse_size("0.5 B")

def test_parse_size_invalid_fractional_bytes_just_over():
    with pytest.raises(ValueError):
        sizes.parse_size("1.0001 KB")

def test_format_size_zero_bytes():
    assert sizes.format_size(0) == "0 B"

def test_format_size_bytes():
    assert sizes.format_size(512) == "512 B"
    assert sizes.format_size(1) == "1 B"

def test_format_size_kib_rounding():
    assert sizes.format_size(1280) == "1.3 KiB"
    assert sizes.format_size(1536) == "1.5 KiB"

def test_format_size_round_up_to_next_unit():
    # 1048575 bytes is just under 1024 KiB, rounds to 1024.0 KiB -> should show 1.0 MiB
    assert sizes.format_size(1048575) == "1.0 MiB"

def test_format_size_large_units():
    assert sizes.format_size(1024**2) == "1.0 MiB"
    assert sizes.format_size(1024**3) == "1.0 GiB"
    assert sizes.format_size(1024**4) == "1.0 TiB"

def test_format_size_negative_raises():
    with pytest.raises(ValueError):
        sizes.format_size(-1)
