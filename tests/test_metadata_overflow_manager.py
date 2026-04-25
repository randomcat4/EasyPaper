from types import SimpleNamespace

from src.agents.metadata_agent.models import StructuralAction
from src.agents.metadata_agent.overflow_manager import OverflowManager


def test_overflow_manager_plans_structural_actions_for_large_overflow():
    manager = OverflowManager()
    generated_sections = {
        "introduction": (
            "\\begin{figure*}\\includegraphics[width=\\textwidth]{fig1}\\label{fig:one}\\end{figure*}\n"
            "\\begin{table}\\label{tab:one}\\end{table}"
        ),
        "conclusion": "",
    }
    paper_plan = SimpleNamespace(sections=[SimpleNamespace(section_type="introduction")])

    actions = manager.plan_overflow_strategy(
        overflow_pages=2.0,
        generated_sections=generated_sections,
        paper_plan=paper_plan,
        figures=[],
    )

    assert actions
    assert any(action.action_type == "create_appendix" for action in actions)
    assert any(action.action_type in {"downgrade_wide", "move_figure", "resize_figure"} for action in actions)


def test_overflow_manager_executes_appendix_move_and_resize():
    manager = OverflowManager()
    generated_sections = {
        "introduction": (
            "\\begin{figure*}\\includegraphics[width=\\textwidth]{fig1}\\label{fig:one}\\end{figure*}"
        )
    }
    section_order = ["introduction", "conclusion"]
    actions = [
        StructuralAction(action_type="create_appendix"),
        StructuralAction(action_type="move_figure", target_id="fig:one", section="introduction"),
        StructuralAction(
            action_type="resize_figure",
            target_id="fig:one",
            section="appendix",
            params={"width": "0.8\\linewidth"},
        ),
    ]

    manager.execute_structural_actions(actions, generated_sections, section_order)

    assert "appendix" in generated_sections
    assert "\\begin{figure" not in generated_sections["introduction"]
    assert "moved to Appendix" in generated_sections["introduction"]
    assert "fig:one" in generated_sections["appendix"]
    assert "appendix" in section_order
