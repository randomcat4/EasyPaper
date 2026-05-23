"""
Shared asset path resolution helpers.

The generation stack accepts metadata-local paths as well as paths relative to
``materials_root``.  This module keeps that precedence consistent across direct
metadata loading, validation, figure collection, and table conversion.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Iterable, Optional


@dataclass
class ResolvedAssetPath:
    original_path: str
    resolved_path: Optional[str]
    candidates: list[str] = field(default_factory=list)

    @property
    def exists(self) -> bool:
        return bool(self.resolved_path and os.path.exists(self.resolved_path))


def _norm(path: str) -> str:
    return os.path.normpath(os.path.expanduser(str(path)))


def _candidate_paths(
    path: str,
    *,
    materials_root: Optional[str] = None,
    fallback_base: Optional[str] = None,
    extra_bases: Optional[Iterable[str]] = None,
) -> list[str]:
    raw = str(path or "").strip()
    if not raw:
        return []
    if os.path.isabs(raw):
        return [_norm(raw)]

    bases: list[str] = []
    for base in [materials_root, fallback_base, *(extra_bases or [])]:
        if base and str(base).strip() and str(base) not in bases:
            bases.append(str(base))

    if not bases:
        return [_norm(raw)]
    return [_norm(os.path.join(base, raw)) for base in bases]


def resolve_asset_path(
    path: str,
    *,
    materials_root: Optional[str] = None,
    fallback_base: Optional[str] = None,
    extra_bases: Optional[Iterable[str]] = None,
) -> ResolvedAssetPath:
    """
    Resolve an asset path with ``materials_root`` precedence.

    Resolution order:
    1. absolute path unchanged
    2. ``materials_root`` + relative path
    3. fallback base + relative path
    4. any extra bases + relative path
    """
    candidates = _candidate_paths(
        path,
        materials_root=materials_root,
        fallback_base=fallback_base,
        extra_bases=extra_bases,
    )
    for candidate in candidates:
        if os.path.exists(candidate):
            return ResolvedAssetPath(
                original_path=str(path or ""),
                resolved_path=candidate,
                candidates=candidates,
            )
    return ResolvedAssetPath(
        original_path=str(path or ""),
        resolved_path=candidates[0] if candidates else None,
        candidates=candidates,
    )


def format_resolution_error(kind: str, path: str, resolved: ResolvedAssetPath) -> str:
    candidates = ", ".join(resolved.candidates) if resolved.candidates else "<none>"
    return (
        f"{kind} file not found: {path} "
        f"(resolved: {resolved.resolved_path}; candidates: {candidates})"
    )
