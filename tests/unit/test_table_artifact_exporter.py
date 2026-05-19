"""Focused tests for durable table artifact export paths."""

from __future__ import annotations

import asyncio
import json

from src.agents.metadata_agent.artifact_exporter import ArtifactExporter


class _Emitter:
    def __init__(self) -> None:
        self.saved = []

    async def artifact_saved(self, **kwargs):
        self.saved.append(kwargs)


def test_save_artifact_persists_canonical_table_review_path(tmp_path) -> None:
    emitter = _Emitter()

    target = asyncio.run(
        ArtifactExporter.save_artifact(
            paper_dir=tmp_path,
            relative_path="analysis/tables/table_review.json",
            content={
                "table_id": "tab:1",
                "severity": "blocking",
                "actionability": "repairable_formatting",
            },
            emitter=emitter,
            category="analysis",
            label="table review",
        )
    )

    assert target == tmp_path / "analysis" / "tables" / "table_review.json"
    assert json.loads(target.read_text(encoding="utf-8"))["table_id"] == "tab:1"
    assert emitter.saved[0]["relative_path"] == "analysis/tables/table_review.json"
    assert emitter.saved[0]["category"] == "analysis"


def test_export_table_artifacts_writes_canonical_files(tmp_path) -> None:
    pdf_src = tmp_path / "source.pdf"
    pdf_src.write_bytes(b"%PDF fake")

    ArtifactExporter.export_table_artifacts(
        tmp_path,
        table_review={"status": "ok", "reviews": []},
        table_review_evolution={"enabled": True, "iterations": []},
        restructure_iterations=[
            {
                "iteration": 1,
                "before": {"table_id": "tab:one"},
                "issues": [{"severity": "warning"}],
                "after": {"final_action": "reverted_original"},
            }
        ],
        section_preview_artifacts={
            "result": {
                "tex": "\\documentclass{article}\\begin{document}x\\end{document}",
                "pdf_path": str(pdf_src),
            }
        },
        final_pdf_table_review={"status": "available_for_review", "issues": []},
    )

    expected = [
        "analysis/tables/table_review.json",
        "analysis/tables/table_review_evolution.json",
        "analysis/tables/table_restructure.review_01.before.json",
        "analysis/tables/table_restructure.review_01.issues.json",
        "analysis/tables/table_restructure.review_01.after.json",
        "analysis/tables/section_preview/result.tex",
        "analysis/tables/section_preview/result.pdf",
        "analysis/tables/final_pdf_table_review.json",
    ]
    for rel_path in expected:
        assert (tmp_path / rel_path).exists(), rel_path


def test_export_directories_include_tables(tmp_path) -> None:
    ArtifactExporter.ensure_export_directories(tmp_path)
    assert (tmp_path / "analysis" / "tables").is_dir()
    assert (tmp_path / "analysis" / "tables" / "section_preview").is_dir()


def test_artifacts_manifest_lists_table_analysis_outputs(tmp_path) -> None:
    ArtifactExporter.write_json_file(
        tmp_path / "analysis" / "tables" / "table_review.json",
        [{"table_id": "tab:1", "severity": "warning"}],
    )
    ArtifactExporter.write_json_file(
        tmp_path / "analysis" / "tables" / "table_review_evolution.json",
        {"enabled": True, "iterations": []},
    )
    ArtifactExporter.write_json_file(
        tmp_path / "analysis" / "tables" / "final_pdf_table_review.json",
        {"tables": []},
    )
    ArtifactExporter.write_text_file(
        tmp_path / "analysis" / "tables" / "section_preview" / "results.tex",
        "\\documentclass{article}\\begin{document}preview\\end{document}",
    )
    (tmp_path / "analysis" / "tables" / "section_preview").mkdir(parents=True, exist_ok=True)
    (tmp_path / "analysis" / "tables" / "section_preview" / "results.pdf").write_bytes(
        b"%PDF-1.4 mock"
    )

    ArtifactExporter.export_artifacts_manifest(
        tmp_path,
        paper_title="Table Artifact Export Test",
        errors=[],
        warnings=[],
        review_iterations=0,
        pdf_path=None,
        total_words=0,
    )

    manifest = json.loads((tmp_path / "artifacts_manifest.json").read_text(encoding="utf-8"))
    rel_paths = {entry["path"] for entry in manifest["files"]}

    assert {
        "analysis/tables/table_review.json",
        "analysis/tables/table_review_evolution.json",
        "analysis/tables/final_pdf_table_review.json",
        "analysis/tables/section_preview/results.tex",
        "analysis/tables/section_preview/results.pdf",
    }.issubset(rel_paths)
