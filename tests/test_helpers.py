from datetime import UTC, datetime

from custom_components.immich_update_tracker.helpers import (
    clean_version,
    is_newer_version,
    normalize_base_url,
    parse_timestamp,
    version_tuple,
)


def test_clean_version():
    assert clean_version("v1.130.2") == "1.130.2"
    assert clean_version(" V2.4.0 ") == "2.4.0"
    assert clean_version(None) is None


def test_version_tuple():
    assert version_tuple("1.130.2") == (1, 130, 2)
    assert version_tuple("garbage") is None


def test_is_newer_version():
    assert is_newer_version("1.131.0", "1.130.2") is True
    assert is_newer_version("1.130.2", "1.130.2") is False
    assert is_newer_version("1.99.0", "1.130.0") is False  # numeric, not lexical
    assert is_newer_version(None, "1.130.2") is None


def test_normalize_base_url():
    assert normalize_base_url("https://immich.example/api/") == "https://immich.example"
    assert normalize_base_url(" https://immich.example/ ") == "https://immich.example"


def test_parse_timestamp():
    assert parse_timestamp("2026-12-03T10:00:00.000Z") == datetime(2026, 12, 3, 10, tzinfo=UTC)
    assert parse_timestamp(None) is None
    assert parse_timestamp("nope") is None
