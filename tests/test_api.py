from datetime import UTC, datetime

from custom_components.immich_update_tracker.api import ImmichUpdateClient


def test_extract_current_version_from_semver_dict():
    data = {"major": 1, "minor": 130, "patch": 2, "prerelease": None, "featureLevel": 3}
    assert ImmichUpdateClient.extract_current_version(data) == "1.130.2"


def test_extract_current_version_from_string_dict():
    assert ImmichUpdateClient.extract_current_version({"version": "v1.130.2"}) == "1.130.2"


def test_extract_current_version_garbage():
    assert ImmichUpdateClient.extract_current_version(["x"]) is None


def test_extract_version_check_payload():
    # The real Immich payload (VersionCheckStateResponseDto).
    data = {"checkedAt": "2026-12-03T09:12:00.000Z", "releaseVersion": "v2.4.0"}
    assert ImmichUpdateClient.extract_latest_version(data) == "2.4.0"
    assert ImmichUpdateClient.extract_checked_at(data) == datetime(2026, 12, 3, 9, 12, tzinfo=UTC)


def test_extract_version_check_never_ran():
    data = {"checkedAt": None, "releaseVersion": None}
    assert ImmichUpdateClient.extract_latest_version(data) is None
    assert ImmichUpdateClient.extract_checked_at(data) is None
