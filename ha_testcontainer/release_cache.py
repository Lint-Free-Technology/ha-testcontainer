"""Checksum-verified cache for GitHub release assets.

The cache is deliberately an optimisation, not a source of truth: a missing,
malformed, or checksum-mismatched entry is ignored and the caller can fetch a
fresh copy.  Entries are keyed by repository, resolved release tag, and asset
name, so different releases can safely coexist.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import urllib.parse
from pathlib import Path

_CACHE_ENV = "HA_RELEASE_ASSET_CACHE"
_SCHEMA_VERSION = 1


def release_asset_cache_dir() -> Path:
    """Return the release-asset cache directory.

    ``HA_RELEASE_ASSET_CACHE`` overrides the default, which follows the XDG
    cache convention and falls back to ``~/.cache``.
    """
    configured = os.environ.get(_CACHE_ENV)
    if configured:
        return Path(configured).expanduser()
    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    cache_home = Path(xdg_cache_home).expanduser() if xdg_cache_home else Path.home() / ".cache"
    return cache_home / "ha-testcontainer" / "release-assets"


def get_cached_release_asset(
    repo: str,
    tag: str,
    asset: str,
    *,
    cache_dir: Path | None = None,
) -> bytes | None:
    """Return a verified cached asset, or ``None`` when it cannot be used."""
    asset_path, metadata_path = _cache_paths(repo, tag, asset, cache_dir)
    try:
        metadata = json.loads(metadata_path.read_text())
        payload = asset_path.read_bytes()
        if not isinstance(metadata, dict) or metadata.get("schema_version") != _SCHEMA_VERSION:
            raise ValueError("unknown metadata schema")
        if (
            metadata.get("repo") != repo
            or metadata.get("tag") != tag
            or metadata.get("asset") != asset
            or metadata.get("size") != len(payload)
            or metadata.get("sha256") != _sha256(payload)
        ):
            raise ValueError("metadata does not match cached asset")
    except (OSError, ValueError, json.JSONDecodeError):
        # Bad cache entries must never be served.  Best-effort removal prevents
        # repeatedly re-reading a corrupt entry and is safe if another process
        # happens to be writing a replacement at the same time.
        _discard(asset_path, metadata_path)
        return None
    return payload


def cache_release_asset(
    repo: str,
    tag: str,
    asset: str,
    payload: bytes,
    *,
    source_url: str,
    cache_dir: Path | None = None,
) -> None:
    """Atomically store *payload* and its integrity metadata in the cache."""
    asset_path, metadata_path = _cache_paths(repo, tag, asset, cache_dir)
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "schema_version": _SCHEMA_VERSION,
        "repo": repo,
        "tag": tag,
        "asset": asset,
        "size": len(payload),
        "sha256": _sha256(payload),
        "source_url": source_url,
    }
    _atomic_write(asset_path, payload)
    _atomic_write(metadata_path, json.dumps(metadata, sort_keys=True).encode() + b"\n")


def _cache_paths(repo: str, tag: str, asset: str, cache_dir: Path | None) -> tuple[Path, Path]:
    # Quote each component so a registry value cannot escape the cache root.
    root = cache_dir if cache_dir is not None else release_asset_cache_dir()
    parts = (urllib.parse.quote(value, safe="") for value in (repo, tag, asset))
    asset_path = root.joinpath(*parts)
    return asset_path, asset_path.with_name(asset_path.name + ".json")


def _atomic_write(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(content)
        temporary_path = Path(temporary.name)
    temporary_path.replace(path)


def _discard(*paths: Path) -> None:
    for path in paths:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()
