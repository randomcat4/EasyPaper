"""
Tests for planner plan-review optimization loop.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agents.planner_agent.models import (
    PaperPlan,
    ParagraphPlan,
    PlanReviewIssue,
    PlanReviewIteration,
    PlanReviewSeverity,
    SectionPlan,
)
from src.agents.planner_agent.planner_agent import PlannerAgent


def _planner_stub() -> PlannerAgent:
    planner = PlannerAgent.__new__(PlannerAgent)
    planner.model_name = "test-model"
    planner.config = MagicMock()
    planner.client = MagicMock()
    planner._last_plan = None
    planner.vlm_service = None
    planner._last_plan_review_summary = None
    planner._last_plan_evolution = None
    return planner


def _intro_plan(key_point: str = "Introduce problem context.") -> PaperPlan:
    return PaperPlan(
        title="Plan Review Test",
        sections=[
            SectionPlan(
                section_type="introduction",
                section_title="Introduction",
                paragraphs=[ParagraphPlan(key_point=key_point, approx_sentences=4)],
            ),
        ],
        contributions=["Contribution A", "Contribution B"],
    )


@pytest.mark.asyncio
async def test_review_loop_iterates_until_blocker_resolved():
    planner = _planner_stub()
    original_plan = _intro_plan()
    optimized_plan = _intro_plan(
        key_point="Introduce problem context and summarize contributions.",
    )

    planner._criticize_plan = AsyncMock(
        side_effect=[
            PlanReviewIteration(
                iteration=1,
                issues=[
                    PlanReviewIssue(
                        issue_id="intro-blocker-1",
                        section_type="introduction",
                        category="coverage",
                        severity=PlanReviewSeverity.BLOCKER,
                        title="Contribution summary missing",
                        description="No contribution summary in introduction.",
                        recommendation="Add contribution-summary intent in final paragraph.",
                    ),
                ],
                changed=False,
            ),
            PlanReviewIteration(iteration=2, issues=[], changed=False),
        ],
    )
    planner._optimize_plan = AsyncMock(return_value=optimized_plan)

    final_plan, summary = await planner._review_and_refine_plan(
        plan=original_plan,
        max_iterations=2,
        enabled=True,
    )

    assert planner._criticize_plan.await_count == 2
    planner._optimize_plan.assert_awaited_once()
    assert final_plan.sections[0].paragraphs[0].key_point.endswith("contributions.")
    assert summary.has_blocking_issues is False
    assert summary.final_status == "passed"
    assert planner.get_last_plan_evolution()["final_status"] == "passed"
    assert planner.get_last_plan_evolution()["iterations"][0]["changed"] is True
    assert "before" in planner.get_last_plan_evolution()["iterations"][0]
    assert "after" in planner.get_last_plan_evolution()["iterations"][0]


@pytest.mark.asyncio
async def test_review_loop_stops_early_when_no_blocker():
    planner = _planner_stub()
    plan = _intro_plan()
    planner._criticize_plan = AsyncMock(
        return_value=PlanReviewIteration(iteration=1, issues=[], changed=False),
    )
    planner._optimize_plan = AsyncMock()

    final_plan, summary = await planner._review_and_refine_plan(
        plan=plan,
        max_iterations=3,
        enabled=True,
    )

    assert planner._criticize_plan.await_count == 1
    planner._optimize_plan.assert_not_called()
    assert final_plan is plan
    assert summary.final_status == "passed"
    assert planner.get_last_plan_evolution()["iterations"][0]["status"] == "passed"


@pytest.mark.asyncio
async def test_soft_signal_only_does_not_trigger_optimizer():
    planner = _planner_stub()
    plan = _intro_plan()
    planner._criticize_plan = AsyncMock(
        return_value=PlanReviewIteration(
            iteration=1,
            issues=[
                PlanReviewIssue(
                    issue_id="intro-soft-1",
                    section_type="introduction",
                    category="venue_norm",
                    severity=PlanReviewSeverity.SOFT,
                    title="Contribution-summary style recommendation",
                    description="A concise contribution summary is preferred.",
                    recommendation="Consider refining final intro paragraph.",
                ),
            ],
            changed=False,
        ),
    )
    planner._optimize_plan = AsyncMock()

    _, summary = await planner._review_and_refine_plan(
        plan=plan,
        max_iterations=2,
        enabled=True,
    )

    planner._optimize_plan.assert_not_called()
    assert summary.soft_signal_count == 1
    assert summary.requires_revision is False
    assert summary.final_status == "pass_with_suggestions"
    assert planner.get_last_plan_evolution()["iterations"][0]["status"] == "pass_with_suggestions"


@pytest.mark.asyncio
async def test_intro_table_major_recommendation_can_refine_without_blocking():
    planner = _planner_stub()
    plan = _intro_plan()
    planner._criticize_plan = AsyncMock(
        return_value=PlanReviewIteration(
            iteration=1,
            issues=[
                PlanReviewIssue(
                    issue_id="intro-table-1",
                    section_type="introduction",
                    category="table_placement",
                    severity=PlanReviewSeverity.MAJOR,
                    title="Result-like table planned in Introduction",
                    description="Treat as a major recommendation, not an absolute rejection.",
                ),
            ],
            changed=False,
        ),
    )
    planner._optimize_plan = AsyncMock(return_value=plan)

    _, summary = await planner._review_and_refine_plan(
        plan=plan,
        max_iterations=2,
        enabled=True,
    )

    planner._optimize_plan.assert_awaited_once()
    assert summary.final_status == "pass_with_suggestions"
    assert planner.get_last_plan_evolution()["iterations"][0]["status"] == "optimizer_unchanged"


@pytest.mark.asyncio
async def test_critic_runtime_failure_does_not_report_passed():
    planner = _planner_stub()
    plan = _intro_plan(
        key_point="Introduce problem context and summarize contributions.",
    )
    planner._llm_json_call = AsyncMock(side_effect=RuntimeError("critic timeout"))
    planner._optimize_plan = AsyncMock(return_value=plan)

    _, summary = await planner._review_and_refine_plan(
        plan=plan,
        max_iterations=1,
        enabled=True,
    )

    assert summary.final_status != "passed"
    assert summary.has_blocking_issues is True
    assert summary.iterations
    assert any(i.issue_id.endswith("critic-failure") for i in summary.iterations[0].issues)
    assert planner.get_last_plan_evolution()["iterations"][0]["status"] == "optimizer_unchanged"


@pytest.mark.asyncio
async def test_review_loop_skipped_does_not_leave_stale_evolution():
    planner = _planner_stub()
    planner._last_plan_evolution = {"enabled": True, "stale": True}

    plan = _intro_plan()
    _, summary = await planner._review_and_refine_plan(
        plan=plan,
        max_iterations=0,
        enabled=False,
    )

    assert summary.final_status == "skipped"
    assert planner.get_last_plan_evolution() is None


@pytest.mark.asyncio
async def test_optimizer_uses_review_issues_prompt_placeholder():
    planner = _planner_stub()
    plan = _intro_plan("Introduce context and summarize contributions.")
    planner.client.chat.completions.create = AsyncMock(
        return_value=MagicMock(
            choices=[
                MagicMock(
                    message=MagicMock(
                        content=plan.model_dump_json(),
                    )
                )
            ]
        )
    )

    revised = await planner._optimize_plan(
        plan,
        [
            PlanReviewIssue(
                issue_id="issue-1",
                section_type="introduction",
                severity=PlanReviewSeverity.MAJOR,
                title="Test issue",
            )
        ],
        iteration=1,
    )

    assert revised.title == plan.title
    planner.client.chat.completions.create.assert_awaited_once()
    user_prompt = planner.client.chat.completions.create.await_args.kwargs["messages"][1]["content"]
    assert "issue-1" in user_prompt
