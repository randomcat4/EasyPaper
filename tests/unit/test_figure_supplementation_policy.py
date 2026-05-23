"""Policy tests for optional EasyPaper figure supplementation."""

from src.agents.metadata_agent.figure_supplementation import (
    analyze_figure_supplementation_need,
)
from src.agents.metadata_agent.figure_generation import preprocess_generated_figures
from src.agents.metadata_agent.artifact_exporter import ArtifactExporter
from src.agents.metadata_agent.models import FigureSpec, PaperMetaData


def _metadata(**overrides):
    data = {
        "title": "Agent Workflow Framework",
        "idea_hypothesis": "We propose a framework for multi-agent workflow planning.",
        "method": "The system uses stages, modules, and components in a pipeline.",
        "data": "Case-study data.",
        "experiments": "We evaluate final outputs.",
        "references": [],
        "enable_figure_supplementation": True,
    }
    data.update(overrides)
    return PaperMetaData(**data)


def test_supplementation_is_default_off() -> None:
    metadata = _metadata(enable_figure_supplementation=False)

    figures, trace = analyze_figure_supplementation_need(metadata)

    assert figures == []
    assert trace["status"] == "disabled"


def test_supplementation_proposes_non_result_pipeline_visual() -> None:
    metadata = _metadata()

    figures, trace = analyze_figure_supplementation_need(metadata)

    assert trace["status"] == "accepted"
    assert len(figures) == 1
    assert figures[0].auto_generate is True
    assert figures[0].target_type != "data_visualization"
    assert figures[0].semantic_role in {"architecture", "pipeline", "conceptual_framework"}
    assert figures[0].supplemental is True
    assert len(figures[0].support_signals) >= 2


def test_existing_non_result_figure_can_suppress_autonomous_addition() -> None:
    metadata = _metadata(
        title="Plain Method",
        idea_hypothesis="We study a method.",
        method="A simple component process.",
        figures=[
            FigureSpec(
                id="fig:architecture",
                caption="Architecture overview.",
                semantic_role="architecture",
            )
        ],
    )

    figures, trace = analyze_figure_supplementation_need(metadata)

    assert figures == []
    assert trace["status"] == "skipped"


def test_artifacts_manifest_surfaces_generation_warnings(tmp_path) -> None:
    ArtifactExporter.export_artifacts_manifest(
        tmp_path,
        paper_title="T",
        errors=[],
        warnings=["Figure supplementation skipped after generation failure: 401"],
        review_iterations=1,
        pdf_path=None,
        total_words=100,
    )

    payload = (tmp_path / "artifacts_manifest.json").read_text(encoding="utf-8")
    assert '"warning_count": 1' in payload
    assert "Figure supplementation skipped" in payload


async def test_preprocess_generated_figures_preserves_existing_openrouter_env(tmp_path, monkeypatch) -> None:
    metadata = _metadata(
        materials_root=str(tmp_path),
        figures=[
            FigureSpec(
                id="fig:auto",
                caption="Architecture",
                auto_generate=True,
                target_type="architecture_diagram",
            )
        ],
    )
    monkeypatch.setenv("OPENROUTER_API_KEY", "existing-key")
    seen = {}

    async def fake_generator(**kwargs):
        seen["key"] = __import__("os").environ.get("OPENROUTER_API_KEY")
        output = tmp_path / "generated.png"
        output.write_bytes(b"png")
        return {"output_paths": {"png": output}}

    await preprocess_generated_figures(
        metadata,
        output_dir=str(tmp_path),
        results_dir=None,
        openrouter_api_key=None,
        generator=fake_generator,
    )

    assert seen["key"] == "existing-key"
