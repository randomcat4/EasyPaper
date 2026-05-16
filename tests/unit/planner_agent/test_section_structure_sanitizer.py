from src.agents.metadata_agent.decomposed_helper import build_subsection_maps
from src.agents.planner_agent.models import (
    FigurePlacement,
    FigureUsagePlan,
    ParagraphPlan,
    PaperPlan,
    SectionPlan,
    SubSectionPlan,
)
from src.agents.planner_agent.planner_agent import PlannerAgent
from src.agents.planner_agent.planner_sections import (
    collapse_singleton_subsections,
    enforce_section_structure_contracts,
)


def test_collapse_singleton_subsection_promotes_paragraphs_to_section_body() -> None:
    paragraph = ParagraphPlan(key_point="Discuss cross-paradigm consistency.")
    section = SectionPlan(
        section_type="discussion",
        section_title="Cross-Paradigm Analysis and Discussion",
        subsections=[
            SubSectionPlan(
                title="Inter-Paradigm Consistency and Structural Self-Representation",
                paragraphs=[paragraph],
            )
        ],
        sectioning_recommended=True,
    )

    collapsed = collapse_singleton_subsections(section)

    assert collapsed.subsections == []
    assert collapsed.paragraphs == [paragraph]
    assert collapsed.sectioning_recommended is False


def test_final_renderer_does_not_emit_heading_for_singleton_subsection() -> None:
    section = SectionPlan(
        section_type="discussion",
        subsections=[
            SubSectionPlan(
                title="Only Child",
                paragraphs=[ParagraphPlan(key_point="Only subsection paragraph.")],
            )
        ],
        sectioning_recommended=True,
    )

    para_subsection_title, subsection_first_para = build_subsection_maps(section)

    assert para_subsection_title == {}
    assert subsection_first_para == {}


def test_section_structure_contracts_clear_stale_sectioning_flag() -> None:
    section = SectionPlan(
        section_type="discussion",
        paragraphs=[ParagraphPlan(key_point="Flat discussion paragraph.")],
        subsections=[],
        sectioning_recommended=True,
    )

    cleaned = enforce_section_structure_contracts(section)

    assert cleaned.subsections == []
    assert cleaned.sectioning_recommended is False


def test_unknown_planner_figure_ids_are_removed_from_plan_contracts() -> None:
    paragraph = ParagraphPlan(
        key_point="Describe the method.",
        figures_to_reference=["fig:known", "fig:hypothetical"],
        figure_usages=[
            FigureUsagePlan(figure_id="fig:hypothetical"),
            FigureUsagePlan(figure_id="fig:known"),
        ],
    )
    plan = PaperPlan(
        sections=[
            SectionPlan(
                section_type="method",
                paragraphs=[paragraph],
                figures=[
                    FigurePlacement(figure_id="fig:known"),
                    FigurePlacement(figure_id="fig:hypothetical"),
                ],
                figures_to_reference=["fig:known", "fig:hypothetical"],
            )
        ],
        wide_figures=["fig:known", "fig:hypothetical"],
    )

    PlannerAgent._sanitize_unknown_figures(plan, {"fig:known"})

    assert [fig.figure_id for fig in plan.sections[0].figures] == ["fig:known"]
    assert plan.sections[0].figures_to_reference == ["fig:known"]
    assert plan.sections[0].paragraphs[0].figures_to_reference == ["fig:known"]
    assert [usage.figure_id for usage in plan.sections[0].paragraphs[0].figure_usages] == ["fig:known"]
    assert plan.wide_figures == ["fig:known"]
