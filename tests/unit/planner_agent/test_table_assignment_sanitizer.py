"""
Tests for planner table-placement sanitation.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agents.planner_agent.models import (
    PaperPlan,
    FigureInfo,
    FigurePlacement,
    PlanRequest,
    SectionPlan,
    TableInfo,
    TablePlacement,
)
from src.agents.planner_agent.planner_agent import PlannerAgent
from src.agents.planner_agent.planner_elements import assign_figures_to_sections, parse_element_assignment
from src.agents.shared.vlm_service import FigureAnalysis


def _planner_stub() -> PlannerAgent:
    planner = PlannerAgent.__new__(PlannerAgent)
    planner.model_name = "test-model"
    planner.config = MagicMock()
    planner.client = MagicMock()
    planner.vlm_service = None
    return planner


def _request_with_table(table: TableInfo) -> PlanRequest:
    return PlanRequest(
        title="Test",
        idea_hypothesis="Idea",
        method="Method",
        data="Data",
        experiments="Experiments",
        tables=[table],
    )


def _request_with_figure(figure: FigureInfo) -> PlanRequest:
    return PlanRequest(
        title="Test",
        idea_hypothesis="Idea",
        method="Method",
        data="Data",
        experiments="Experiments",
        figures=[figure],
    )


def _result_table(table_id: str = "tab:zero_shot_overview") -> TableInfo:
    return TableInfo(
        id=table_id,
        caption="Overview of BLIP-2 results on zero-shot vision-language tasks.",
        description="Comparison across VQA, captioning, and retrieval metrics.",
        content="Model | VQA acc | CIDEr\nFlamingo | 56.3 | -\nBLIP-2 | 65.0 | 121.6",
    )


def _result_figure(figure_id: str = "fig:main_results") -> FigureInfo:
    return FigureInfo(
        id=figure_id,
        caption="Main benchmark accuracy results.",
        description="Performance comparison and ablation metrics.",
        semantic_role="result_plot",
    )


def _plan(*section_types: str) -> PaperPlan:
    return PaperPlan(
        title="Test",
        sections=[
            SectionPlan(section_type=section_type, section_title=section_type.title())
            for section_type in section_types
        ],
    )


@pytest.mark.asyncio
async def test_prepopulated_intro_result_table_moves_to_experiment():
    planner = _planner_stub()
    table = _result_table()
    plan = _plan("introduction", "experiment", "conclusion")
    plan.sections[0].tables = [TablePlacement(table_id=table.id)]

    await planner._assign_figure_table_definitions(plan, _request_with_table(table))

    assert plan.sections[0].tables == []
    assert [t.table_id for t in plan.get_section("experiment").tables] == [table.id]


@pytest.mark.asyncio
async def test_unassigned_intro_result_table_remaps_before_append():
    planner = _planner_stub()
    table = _result_table()
    plan = _plan("introduction", "analysis", "conclusion")
    planner._llm_json_call = AsyncMock(return_value={table.id: "introduction"})

    await planner._assign_figure_table_definitions(plan, _request_with_table(table))

    assert plan.sections[0].tables == []
    assert [t.table_id for t in plan.get_section("analysis").tables] == [table.id]


@pytest.mark.asyncio
async def test_result_table_never_remaps_to_related_work():
    planner = _planner_stub()
    table = _result_table()
    plan = _plan("introduction", "related_work", "method", "conclusion")
    plan.sections[0].tables = [TablePlacement(table_id=table.id)]

    await planner._assign_figure_table_definitions(plan, _request_with_table(table))

    assert plan.get_section("related_work").tables == []
    assert [t.table_id for t in plan.get_section("method").tables] == [table.id]


@pytest.mark.asyncio
async def test_no_safe_destination_drops_intro_table_definition():
    planner = _planner_stub()
    table = _result_table()
    plan = _plan("introduction", "related_work", "conclusion")
    plan.sections[0].tables = [TablePlacement(table_id=table.id)]

    await planner._assign_figure_table_definitions(plan, _request_with_table(table))

    assert plan.get_section("introduction").tables == []
    assert plan.get_section("related_work").tables == []


@pytest.mark.asyncio
async def test_suffixed_result_section_is_valid_destination():
    planner = _planner_stub()
    table = _result_table()
    plan = _plan("introduction", "results_2", "experiment", "conclusion")
    plan.sections[0].tables = [TablePlacement(table_id=table.id)]

    await planner._assign_figure_table_definitions(plan, _request_with_table(table))

    assert plan.sections[0].tables == []
    assert [t.table_id for t in plan.get_section("results_2").tables] == [table.id]


@pytest.mark.asyncio
async def test_conceptual_intro_table_remains_in_intro():
    planner = _planner_stub()
    table = TableInfo(
        id="tab:notation",
        caption="Notation overview",
        description="Conceptual terminology and variables used throughout the paper.",
    )
    plan = _plan("introduction", "experiment", "conclusion")
    plan.sections[0].tables = [TablePlacement(table_id=table.id)]

    await planner._assign_figure_table_definitions(plan, _request_with_table(table))

    assert [t.table_id for t in plan.get_section("introduction").tables] == [table.id]
    assert plan.get_section("experiment").tables == []


@pytest.mark.asyncio
async def test_prepopulated_method_result_figure_moves_to_result():
    planner = _planner_stub()
    figure = _result_figure()
    plan = _plan("introduction", "method", "result", "conclusion")
    plan.get_section("method").figures = [FigurePlacement(figure_id=figure.id)]

    await planner._assign_figure_table_definitions(plan, _request_with_figure(figure))

    assert plan.get_section("method").figures == []
    assert [f.figure_id for f in plan.get_section("result").figures] == [figure.id]


@pytest.mark.asyncio
async def test_unassigned_intro_result_figure_remaps_before_append():
    planner = _planner_stub()
    figure = _result_figure()
    plan = _plan("introduction", "analysis", "conclusion")
    planner._llm_json_call = AsyncMock(return_value={figure.id: "introduction"})

    await planner._assign_figure_table_definitions(plan, _request_with_figure(figure))

    assert plan.get_section("introduction").figures == []
    assert [f.figure_id for f in plan.get_section("analysis").figures] == [figure.id]


def test_supplemental_architecture_figure_stays_in_method_despite_results_word():
    figure = FigureInfo(
        id="fig:supplemental-architecture",
        caption="Architecture overview.",
        description="This visual is non-result explanatory material and does not preview empirical results.",
        section="method",
        semantic_role="architecture",
        supplementation_rationale=(
            "EasyPaper adds this architecture figure because the metadata exposes "
            "independent support signals. The visual is non-result explanatory "
            "material, not a preview of empirical results."
        ),
        supplemental=True,
        generated_by="easypaper_figure_supplementation",
    )
    section_order = [
        {"section_type": "introduction"},
        {"section_type": "method"},
        {"section_type": "result"},
        {"section_type": "conclusion"},
    ]

    assignment = assign_figures_to_sections([figure], section_order)

    assert assignment[figure.id] == "method"


def test_vlm_result_role_overrides_non_result_metadata_section():
    figure = FigureInfo(
        id="fig:self-enhancement-radar",
        caption="Self-Enhancement Radar Chart",
        description="Agent and human self-rating percentiles across personality dimensions.",
        section="method",
    )
    analyses = {
        figure.id: FigureAnalysis(
            semantic_role="result_comparison",
            message="Compares LLM agent and human self-enhancement outcomes.",
            suggested_section="result",
        )
    }
    section_order = [
        {"section_type": "introduction"},
        {"section_type": "method"},
        {"section_type": "result"},
        {"section_type": "conclusion"},
    ]

    assignment = assign_figures_to_sections([figure], section_order, analyses)

    assert assignment[figure.id] == "result"


def test_parse_assignment_honors_supplemental_non_result_role():
    figure = FigureInfo(
        id="fig:supplemental-architecture",
        caption="Architecture overview.",
        description="Non-result architecture figure; not a preview of empirical results.",
        section="method",
        semantic_role="architecture",
        supplementation_rationale="Explains modules and workflow without presenting empirical results.",
    )
    plan = _plan("introduction", "method", "result", "conclusion")

    assignment = parse_element_assignment(
        '{"fig:supplemental-architecture": "method"}',
        {figure.id: figure},
        plan,
    )

    assert assignment[figure.id] == "method"
