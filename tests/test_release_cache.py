"""Unit tests for the checksum-verified release asset cache."""

from __future__ import annotations

from pathlib import Path

from ha_testcontainer.release_cache import cache_release_asset, get_cached_release_asset


def test_corrupted_entry_is_not_reused(tmp_path: Path) -> None:
    cache_release_asset(
        "owner/repo",
        "v1.0.0",
        "release.zip",
        b"original archive",
        source_url="https://github.com/owner/repo/archive/refs/tags/v1.0.0.zip",
        cache_dir=tmp_path,
    )
    cached_asset = next(tmp_path.rglob("release.zip"))
    cached_asset.write_bytes(b"corrupted archive")

    assert (
        get_cached_release_asset(
            "owner/repo", "v1.0.0", "release.zip", cache_dir=tmp_path
        )
        is None
    )
    assert not cached_asset.exists()
