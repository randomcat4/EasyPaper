import pytest

from src.agents.reviewer_agent.checkers.structure_check import StructureChecker
from src.agents.reviewer_agent.models import ReviewContext


@pytest.mark.asyncio
async def test_structure_checker_blocks_empty_subsection_with_only_floats() -> None:
    checker = StructureChecker()
    content = r"""
\subsection{Taxonomy}

This paragraph explains the taxonomy and provides enough prose to establish
the first subsection as real content.

\subsection{Model Architecture and Training Objectives}
\begin{table*}[htbp]
\centering
\caption{A table}\label{tab:x}
\begin{tabular}{lc}
\toprule
A & B \\
\bottomrule
\end{tabular}
\end{table*}
"""

    result = await checker.check(
        ReviewContext(
            sections={"method": content},
            word_counts={"method": 30},
            metadata={"review_structure_gate_enabled": True},
        )
    )

    assert result.passed is False
    assert result.severity == "error"
    assert result.details["violations"][0]["issue_type"] == "empty_subsection"
    assert (
        result.details["section_feedbacks"][0]["issue_type"]
        == "empty_subsection"
    )


@pytest.mark.asyncio
async def test_structure_checker_allows_subsection_with_substantive_prose() -> None:
    checker = StructureChecker()
    content = r"""
\subsection{Model Architecture and Training Objectives}

The model architecture uses a compact denoising backbone trained with paired
clean and corrupted document sequences. Its objective combines structural
layout recovery with token-level correction so the downstream retriever sees
stable text spans.
"""

    result = await checker.check(
        ReviewContext(
            sections={"method": content},
            word_counts={"method": 35},
            metadata={
                "review_structure_gate_enabled": True,
                "structure_gate_min_paragraph_threshold": 10,
            },
        )
    )

    assert result.passed is True
