"""Lifecycle checks for figure validation hooks."""

import inspect

from src.agents.metadata_agent.orchestrator import ReviewOrchestrator
from src.agents.typesetter_agent.typesetter_helpers import validate_resolved_figure_includes


def test_review_orchestration_validates_figure_contract_before_compile() -> None:
    source = inspect.getsource(ReviewOrchestrator._run_review_orchestration)

    first_validation = source.index("validate_assigned_figure_labels_and_refs")
    first_compile = source.index("self.host._compile_pdf")

    assert first_validation < first_compile


def test_post_typesetter_include_validation_detects_missing_resolved_asset(tmp_path) -> None:
    tex = tmp_path / "main.tex"
    tex.write_text(
        r"""
\documentclass{article}
\usepackage{graphicx}
\begin{document}
\includegraphics{figures/missing-figure}
\end{document}
""",
        encoding="utf-8",
    )

    errors = validate_resolved_figure_includes(str(tex), {})

    assert errors == ["Resolved figure include target is missing: figures/missing-figure"]
