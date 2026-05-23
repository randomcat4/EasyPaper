"""Schema coverage for FigureSpec AcademicDreamer fields."""

from src.agents.metadata_agent.models import FigureSpec


def test_figure_spec_preserves_generation_fields() -> None:
    fig = FigureSpec(
        id="fig:architecture",
        caption="Model overview.",
        description="Block diagram of the proposed method.",
        auto_generate=True,
        generation_prompt="Illustrate the model pipeline.",
        style="ICML-style diagram",
        target_type="architecture_diagram",
    )

    payload = fig.model_dump()

    assert payload["generation_prompt"] == "Illustrate the model pipeline."
    assert payload["style"] == "ICML-style diagram"
    assert payload["target_type"] == "architecture_diagram"


def test_figure_spec_preserves_supplementation_provenance() -> None:
    fig = FigureSpec(
        id="fig:supplemental-architecture",
        caption="Architecture overview.",
        semantic_role="architecture",
        supplementation_rationale="Needed to explain the method's component flow.",
        supplemental=True,
        generated_by="easypaper_figure_supplementation",
        support_signals=["metadata_structure_terms", "process_or_component_signals"],
    )

    payload = fig.model_dump()

    assert payload["semantic_role"] == "architecture"
    assert payload["supplemental"] is True
    assert payload["generated_by"] == "easypaper_figure_supplementation"
    assert payload["support_signals"] == [
        "metadata_structure_terms",
        "process_or_component_signals",
    ]
