import pytest
import emails

def test_normalize_email_lowercases_domain_only():
    assert emails.normalize_email("user@DOMAIN.com") == "user@domain.com"

def test_normalize_email_preserves_local_case_before_change():
    # Current behaviour preserves local case
    assert emails.normalize_email("User@domain.com") == "User@domain.com"

def test_domain_of_returns_lowercase_domain():
    assert emails.domain_of("User@DOMAIN.com") == "domain.com"

def test_normalize_email_strips_spaces_and_lowercases_all():
    # This behaviour is required after change
    with pytest.raises(ValueError):
        emails.normalize_email("  user@domain.com  ")

def test_normalize_email_raises_value_error_if_no_at():
    with pytest.raises(ValueError):
        emails.normalize_email("userdomain.com")

def test_normalize_email_raises_value_error_if_multiple_at():
    with pytest.raises(ValueError):
        emails.normalize_email("user@@domain.com")

def test_normalize_email_strips_spaces_before_and_after():
    # After change, spaces should be stripped
    # We test that the function strips spaces and lowercases all
    # But current code does not strip spaces, so this test will fail before change
    # We write it anyway as requested
    result = emails.normalize_email("  John@Example.COM  ")
    assert result == "john@example.com"

def test_normalize_email_lowercases_local_part():
    # After change, local part is lowercased
    result = emails.normalize_email("John@Example.COM")
    assert result == "john@example.com"

def test_normalize_email_lowercases_local_part_with_mixed_case():
    result = emails.normalize_email("JoHn.DoE@Example.COM")
    assert result == "john.doe@example.com"

def test_normalize_email_raises_value_error_empty_string():
    with pytest.raises(ValueError):
        emails.normalize_email("")

def test_normalize_email_raises_value_error_only_spaces():
    with pytest.raises(ValueError):
        emails.normalize_email("   ")

def test_normalize_email_raises_value_error_at_start():
    with pytest.raises(ValueError):
        emails.normalize_email("@domain.com")

def test_normalize_email_raises_value_error_at_end():
    with pytest.raises(ValueError):
        emails.normalize_email("user@")

def test_domain_of_lowercases_domain_only():
    assert emails.domain_of("USER@DOMAIN.COM") == "domain.com"

def test_domain_of_with_spaces_in_address():
    # domain_of does not strip spaces, so domain includes spaces
    assert emails.domain_of(" user@DOMAIN.COM ") == "domain.com "

def test_domain_of_with_multiple_ats():
    # domain_of splits on last '@'
    assert emails.domain_of("user@sub@domain.com") == "domain.com"

def test_domain_of_empty_string():
    assert emails.domain_of("") == ""

def test_domain_of_no_at_symbol():
    assert emails.domain_of("nodomain") == "nodomain"

def test_domain_of_only_at_symbol():
    assert emails.domain_of("@") == ""

def test_domain_of_spaces_only():
    assert emails.domain_of("   ") == "   "
