"""Tests for the econ/finance artifact manifest v1 contract."""
from __future__ import annotations

import pytest

from src.agents.metadata_agent.artifact_manifest import (
    MANIFEST_VERSION,
    ArtifactManifestError,
    normalize_artifact_manifest,
)


def test_manifest_version_materials_root_and_empty_artifacts_are_valid(tmp_path):
    root = tmp_path / "materials"
    root.mkdir()
    manifest = {
        "version": MANIFEST_VERSION,
        "materials_root": str(root),
        "source_agent": "local_econ_analysis",
        "figures": [],
        "tables": [],
    }

    normalized = normalize_artifact_manifest(manifest)

    assert normalized.version == MANIFEST_VERSION
    assert normalized.materials_root == root.resolve()
    assert normalized.source_agent == "local_econ_analysis"
    assert normalized.figures == []
    assert normalized.tables == []


def test_manifest_version_must_match(tmp_path):
    root = tmp_path / "materials"
    root.mkdir()
    manifest = {
        "version": 1,
        "materials_root": str(root),
        "figures": [],
        "tables": [],
    }

    with pytest.raises(ArtifactManifestError, match="version"):
        normalize_artifact_manifest(manifest)


def test_manifest_artifacts_require_id_path_section_and_caption(tmp_path):
    root = tmp_path / "materials"
    (root / "figures").mkdir(parents=True)
    (root / "figures" / "main.pdf").write_bytes(b"%PDF-1.4\n")
    manifest = {
        "version": MANIFEST_VERSION,
        "materials_root": str(root),
        "figures": [
            {
                "id": "fig:main",
                "path": "figures/main.pdf",
                "section": "results",
            }
        ],
        "tables": [],
    }

    with pytest.raises(ArtifactManifestError, match="caption"):
        normalize_artifact_manifest(manifest)


def test_manifest_normalizes_artifact_to_absolute_safe_path(tmp_path):
    root = tmp_path / "materials"
    (root / "figures").mkdir(parents=True)
    figure = root / "figures" / "main.pdf"
    figure.write_bytes(b"%PDF-1.4\n")
    manifest = {
        "version": MANIFEST_VERSION,
        "materials_root": str(root),
        "figures": [
            {
                "id": "fig:main",
                "path": "figures/main.pdf",
                "section": "results",
                "caption": "Main estimates.",
            }
        ],
        "tables": [],
    }

    normalized = normalize_artifact_manifest(manifest)

    assert normalized.figures[0].resolved_path == figure.resolve()
    assert normalized.figures[0].latex_path == str(figure.resolve()).replace("\\", "/")
    assert normalized.figures[0].semantic_role == "result_figure"
    assert normalized.figures[0].target_type == "data_visualization"
