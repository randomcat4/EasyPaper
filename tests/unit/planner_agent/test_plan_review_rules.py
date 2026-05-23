"""
Tests for deterministic planner review rules.
"""

from src.agents.planner_agent.models import (
    PaperPlan,
    ParagraphPlan,
    ParagraphPresentation,
    SectionPlan,
    FigurePlacement,
    TablePlacement,
)
from src.agents.planner_agent.planner_agent import PlannerAgent
from src.agents.planner_agent.plan_review_rules import (
    classify_figure_semantics,
    classify_intro_table_semantics,
    deterministic_plan_review_issues,
    is_contribution_summary_paragraph,
)


def test_contribution_summary_with_closing_guidance_requires_terminal_list():
    paragraph = ParagraphPlan(
        key_point="Summarize our contributions.",
        role="conclusion",
        presentation=ParagraphPresentation(
            mode="prose_with_list",
            list_label="In summary, our contributions are:",
            list_items=["We introduce a method.", "We evaluate it."],
            closing_guidance="Close with a roadmap sentence.",
        ),
    )
    section = SectionPlan(section_type="introduction", paragraphs=[paragraph])
    plan = PaperPlan(title="Test", sections=[section])

    assert is_contribution_summary_paragraph(section, paragraph)
    issues = deterministic_plan_review_issues(plan)

    assert len(issues) == 1
    assert issues[0].severity == "major"
    assert issues[0].category == "presentation"
    assert "terminal" in issues[0].recommendation.lower()


def test_ordinary_prose_with_list_can_keep_closing_guidance():
    paragraph = ParagraphPlan(
        key_point="Compare three design options.",
        role="analysis",
        presentation=ParagraphPresentation(
            mode="prose_with_list",
            list_label="The tradeoffs are:",
            list_items=["Latency.", "Cost.", "Accuracy."],
            closing_guidance="Close by choosing the most practical option.",
        ),
    )
    section = SectionPlan(section_type="method", paragraphs=[paragraph])
    plan = PaperPlan(title="Test", sections=[section])

    assert not is_contribution_summary_paragraph(section, paragraph)
    assert deterministic_plan_review_issues(plan) == []


def test_intro_result_table_definition_is_major_issue():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="introduction",
                tables=[
                    TablePlacement(
                        table_id="tab:main-results",
                        semantic_role="performance comparison",
                    )
                ],
            )
        ],
    )
    provenance = {
        "tab:main-results": {
            "caption": "Main benchmark results",
            "description": "Accuracy comparison across VQA models.",
            "content": "model, accuracy",
        }
    }

    issues = deterministic_plan_review_issues(plan, table_provenance=provenance)

    assert len(issues) == 1
    assert issues[0].category == "table_placement"
    assert issues[0].severity == "major"
    assert "result-like table" in issues[0].title.lower()


def test_intro_conceptual_table_is_allowed():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="introduction",
                tables_to_reference=["tab:notation"],
                paragraphs=[
                    ParagraphPlan(
                        key_point="Introduce notation.",
                        tables_to_reference=["tab:notation"],
                    )
                ],
            )
        ],
    )
    provenance = {
        "tab:notation": {
            "caption": "Notation overview",
            "description": "Conceptual terminology and variables used in the paper.",
        }
    }

    assert deterministic_plan_review_issues(plan, table_provenance=provenance) == []


def test_intro_results_overview_table_is_still_major_issue():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="introduction",
                tables=[
                    TablePlacement(
                        table_id="tab:zero_shot_overview",
                        semantic_role="overview",
                    )
                ],
            )
        ],
    )
    provenance = {
        "tab:zero_shot_overview": {
            "caption": "Overview of results on zero-shot vision-language tasks.",
            "description": "Comparison across VQA, captioning, and retrieval metrics.",
        }
    }

    issues = deterministic_plan_review_issues(plan, table_provenance=provenance)

    assert len(issues) == 1
    assert issues[0].category == "table_placement"
    assert issues[0].severity == "major"


def test_intro_result_table_reference_is_allowed_when_not_defined_there():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="introduction",
                tables_to_reference=["tab:zero_shot_overview"],
                paragraphs=[
                    ParagraphPlan(
                        key_point="Quote headline result.",
                        tables_to_reference=["tab:zero_shot_overview"],
                    )
                ],
            ),
            SectionPlan(
                section_type="experiment",
                tables=[TablePlacement(table_id="tab:zero_shot_overview")],
            ),
        ],
    )
    provenance = {
        "tab:zero_shot_overview": {
            "caption": "Overview of results on zero-shot vision-language tasks.",
            "description": "Comparison across VQA, captioning, and retrieval metrics.",
        }
    }

    assert deterministic_plan_review_issues(plan, table_provenance=provenance) == []


def test_zero_shot_table_id_classifies_as_result_like_without_provenance():
    assert classify_intro_table_semantics("tab:zero_shot_overview") == "result_like"


def test_observed_zero_shot_overview_metadata_classifies_as_result_like():
    provenance = {
        "tab:zero_shot_overview": {
            "caption": "Overview of BLIP-2 results on various zero-shot vision-language tasks.",
            "description": "Comparison against Flamingo on VQA, captioning, and retrieval metrics.",
            "content": (
                "| Model | #Trainable | VQA acc | NoCaps CIDEr | Flickr TR@1 |\n"
                "| Flamingo | 10.2B | 56.3 | - | - |\n"
                "| BLIP-2 | 188M | 65.0 | 121.6 | 97.6 |"
            ),
        }
    }

    assert (
        classify_intro_table_semantics(
            "tab:zero_shot_overview",
            table_provenance=provenance,
        )
        == "result_like"
    )


def test_intro_dataset_problem_setup_table_can_be_intro_suitable():
    provenance = {
        "tab:dataset_overview": {
            "caption": "Dataset overview and problem setup.",
            "description": "Background setting and variables used throughout the paper.",
        }
    }

    assert (
        classify_intro_table_semantics(
            "tab:dataset_overview",
            table_provenance=provenance,
        )
        == "intro_suitable"
    )


def test_result_figure_in_method_is_major_issue():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="method",
                figures=[FigurePlacement(figure_id="fig:main-results")],
                paragraphs=[
                    ParagraphPlan(
                        key_point="Explain method.",
                        figures_to_reference=["fig:main-results"],
                    )
                ],
            )
        ],
    )
    provenance = {
        "fig:main-results": {
            "caption": "Benchmark accuracy results.",
            "description": "Performance comparison and ablation results.",
        }
    }

    issues = deterministic_plan_review_issues(plan, figure_provenance=provenance)

    assert len(issues) == 1
    assert issues[0].category == "figure_placement"
    assert issues[0].severity == "major"


def test_method_architecture_figure_with_usage_is_allowed():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="method",
                figures=[
                    FigurePlacement(
                        figure_id="fig:architecture",
                        semantic_role="architecture",
                    )
                ],
                paragraphs=[
                    ParagraphPlan(
                        key_point="Describe modules.",
                        figures_to_reference=["fig:architecture"],
                    )
                ],
            )
        ],
    )
    provenance = {
        "fig:architecture": {
            "caption": "Architecture overview.",
            "semantic_role": "architecture",
            "supplementation_rationale": "Explains the component structure.",
        }
    }

    assert deterministic_plan_review_issues(plan, figure_provenance=provenance) == []


def test_assigned_figure_without_paragraph_usage_is_major_issue():
    plan = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="result",
                figures=[FigurePlacement(figure_id="fig:curve")],
                paragraphs=[ParagraphPlan(key_point="Discuss results.")],
            )
        ],
    )

    issues = deterministic_plan_review_issues(plan)

    assert len(issues) == 1
    assert issues[0].category == "figure_usage"
    assert issues[0].severity == "major"


def test_figure_semantics_uses_supplemental_role_before_result_words():
    provenance = {
        "fig:pipeline": {
            "semantic_role": "pipeline",
            "caption": "Pipeline overview before results.",
            "description": "Non-result workflow figure.",
        }
    }

    assert (
        classify_figure_semantics("fig:pipeline", figure_provenance=provenance)
        == "non_result_visual"
    )


def test_plan_review_preserves_non_result_figure_removed_by_optimizer():
    previous = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="method",
                figures=[
                    FigurePlacement(
                        figure_id="fig:supplemental-architecture",
                        semantic_role="architecture",
                        is_wide=True,
                    )
                ],
                paragraphs=[ParagraphPlan(key_point="Describe the workflow.")],
            ),
            SectionPlan(section_type="result"),
        ],
        wide_figures=["fig:supplemental-architecture"],
    )
    revised = PaperPlan(
        title="Test",
        sections=[
            SectionPlan(
                section_type="method",
                paragraphs=[ParagraphPlan(key_point="Describe the workflow.")],
            ),
            SectionPlan(section_type="result"),
        ],
    )
    provenance = {
        "fig:supplemental-architecture": {
            "semantic_role": "architecture",
            "supplemental": True,
            "supplementation_rationale": "Clarifies the component workflow.",
        }
    }

    PlannerAgent._preserve_non_result_figure_assignments(previous, revised, provenance)
    PlannerAgent._ensure_figure_usage_contracts(revised)

    method = revised.sections[0]
    assert [fig.figure_id for fig in method.figures] == ["fig:supplemental-architecture"]
    assert method.paragraphs[0].figures_to_reference == ["fig:supplemental-architecture"]
    assert revised.wide_figures == ["fig:supplemental-architecture"]


def test_dataset_benchmark_statistics_table_is_result_like():
    provenance = {
        "tab:dataset_statistics": {
            "caption": "Dataset benchmark statistics and comparison.",
            "description": "Accuracy and F1 scores across evaluation splits.",
        }
    }

    assert (
        classify_intro_table_semantics(
            "tab:dataset_statistics",
            table_provenance=provenance,
        )
        == "result_like"
    )
