"""
Tests for planner table-placement sanitation.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agents.planner_agent.models import (
    PaperPlan,
    PlanRequest,
    SectionPlan,
    TableInfo,
    TablePlacement,
)
from src.agents.planner_agent.planner_agent import PlannerAgent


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


def _result_table(table_id: str = "tab:zero_shot_overview") -> TableInfo:
    return TableInfo(
        id=table_id,
        caption="Overview of BLIP-2 results on zero-shot vision-language tasks.",
        description="Comparison across VQA, captioning, and retrieval metrics.",
        content="Model | VQA acc | CIDEr\nFlamingo | 56.3 | -\nBLIP-2 | 65.0 | 121.6",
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
