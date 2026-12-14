from backend.cred_gathering import parse_expiry


def test_live_credential_with_expiry_label():
    assert parse_expiry("ISSUED ON\nJul 9, 2026\nEXPIRES ON\nJuly 9, 2028\n") == "2028-07-09"


def test_expired_credential_uses_banner():
    text = "schedule\nEXPIRED ON OCTOBER 19, 2026\nThis credential has expired and is no longer valid.\n119001141"
    assert parse_expiry(text) == "2026-10-19"


def test_no_label_or_does_not_expire_is_none():
    assert parse_expiry("ISSUED ON\nOct 9, 2024\n") is None
    assert parse_expiry("EXPIRES ON\nDoes not expire\n") is None
