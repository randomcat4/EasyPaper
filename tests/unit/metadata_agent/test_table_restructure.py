import pytest

from src.agents.metadata_agent.table_restructure import run_table_restructure_loop


ORIGINAL = r"""
\begin{table*}[htbp]
\centering
\scriptsize
\caption{Win rate}\label{tab:win}
\begin{tabular}{lcccccc}
Category & VQA Win & VQA Lose & VQA Rate & DUDE Win & DUDE Lose & DUDE Rate \\
Revise meta & 94 & 6 & 0.94 & 86 & 14 & 0.86 \\
\end{tabular}
\end{table*}
"""


PROPOSED = r"""
\begin{table*}[htbp]
\centering
\small
\caption{Win rate}\label{tab:win}
\begin{tabular}{lccc}
Category & Dataset & Win/Lose & Rate \\
Revise meta & VQA & 94/6 & 0.94 \\
Revise meta & DUDE & 86/14 & 0.86 \\
\end{tabular}
\end{table*}
"""


class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Message(content)


class _Response:
    def __init__(self, content):
        self.choices = [_Choice(content)]


class _Completions:
    def __init__(self, responses):
        self.responses = list(responses)

    async def create(self, **kwargs):
        return _Response(self.responses.pop(0))


class _Chat:
    def __init__(self, responses):
        self.completions = _Completions(responses)


class _Client:
    def __init__(self, responses):
        self.chat = _Chat(responses)


def _bundle():
    return {
        "status": "ok",
        "reviews": [
            {
                "table_id": "tab:win",
                "section_type": "results",
                "source_kind": "user_provided",
                "typography_decision": {
                    "current_commands": ["\\scriptsize"],
                    "density_class": "wide",
                    "scriptsize_justified": False,
                },
            }
        ],
        "paper_level_findings": [
            {
                "type": "table_font_inconsistent",
                "severity": "warning",
                "restructure_candidate": True,
                "evidence": {
                    "max_shrink_table": {"table_id": "tab:win"},
                    "font_rank_gap": 2,
                },
            }
        ],
    }


@pytest.mark.asyncio
async def test_table_restructure_applies_only_after_critic_approval():
    client = _Client(
        [
            '{"can_restructure": true, "reason": "font gap requires schema check"}',
            (
                '{"proposed_latex": '
                + repr(PROPOSED).replace("'", '"')
                + ', "preservation_proof": "same category, datasets, win/lose counts, and rates"}'
            ),
            '{"passed": true, "reason": "all values and grouping preserved"}',
        ]
    )

    result = await run_table_restructure_loop(
        client=client,
        model_name="test-model",
        generated_sections={"results": ORIGINAL},
        converted_tables={"tab:win": ORIGINAL},
        table_review_bundle=_bundle(),
        enabled=True,
        max_iterations=1,
    )

    assert result.approved_rewrite_count == 1
    assert "\\small" in result.converted_tables["tab:win"]
    assert "94/6" in result.generated_sections["results"]
    assert result.evolution["final_status"] == "approved"


@pytest.mark.asyncio
async def test_table_restructure_keeps_original_when_precheck_rejects():
    client = _Client(['{"can_restructure": false, "reason": "aesthetic only"}'])

    result = await run_table_restructure_loop(
        client=client,
        model_name="test-model",
        generated_sections={"results": ORIGINAL},
        converted_tables={"tab:win": ORIGINAL},
        table_review_bundle=_bundle(),
        enabled=True,
        max_iterations=1,
    )

    assert result.approved_rewrite_count == 0
    assert result.converted_tables["tab:win"] == ORIGINAL
    assert result.evolution["final_status"] == "reverted_original"
