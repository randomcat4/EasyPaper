import sys
from types import SimpleNamespace

from PIL import Image

from src.agents.metadata_agent.compile_support import ensure_figures_defined
from src.agents.metadata_agent.decomposed_helper import prepare_paragraph_generation_inputs
from src.agents.metadata_agent.latex_helpers import (
    enforce_figure_placement,
    detect_contextless_figure_pages,
    repair_float_markers,
    repair_hardcoded_figure_references,
    repair_non_owner_figure_references,
    validate_assigned_figure_labels_and_refs,
    validate_figure_layout_contract,
)
from src.agents.metadata_agent.prompt_support import format_research_context_for_prompt
from src.agents.metadata_agent.metadata_utils import convert_figures_for_latex
from src.agents.metadata_agent.models import FigureSpec, PaperMetaData, StructuralAction
from src.agents.metadata_agent.overflow_manager import OverflowManager
from src.models.evidence_graph import (
    ClaimNode,
    ClaimNodeType,
    DAGEdge,
    EdgeType,
    EvidenceDAG,
    EvidenceNode,
    EvidenceNodeType,
)
from src.agents.shared.template_analyzer import TemplateAnalyzer


class _Section(SimpleNamespace):
    def _all_paragraphs(self):
        return getattr(self, "paragraphs", [])

    def get_figure_ids_to_define(self):
        return [p.figure_id for p in getattr(self, "figures", [])]


def _section(section_type: str, figure_ids: list[str]) -> _Section:
    return _Section(
        section_type=section_type,
        figures=[SimpleNamespace(figure_id=fig_id, is_wide=False) for fig_id in figure_ids],
        paragraphs=[],
    )


def test_multi_figure_injection_ignores_inserted_float_blocks_for_paragraph_anchors() -> None:
    plan = SimpleNamespace(
        sections=[
            _Section(
                section_type="result",
                figures=[
                    SimpleNamespace(figure_id="fig:a", is_wide=False),
                    SimpleNamespace(figure_id="fig:b", is_wide=False),
                ],
                paragraphs=[
                    SimpleNamespace(
                        figure_usages=[
                            SimpleNamespace(
                                figure_id="fig:a",
                                mode="define",
                                rhetorical_role="introduce",
                                supported_claim="first result",
                            )
                        ],
                    ),
                    SimpleNamespace(
                        figure_usages=[
                            SimpleNamespace(
                                figure_id="fig:b",
                                mode="define",
                                rhetorical_role="analyze",
                                supported_claim="second result",
                            )
                        ],
                    ),
                ],
            )
        ]
    )
    figures = [
        FigureSpec(id="fig:a", caption="First Result"),
        FigureSpec(id="fig:b", caption="Second Result"),
    ]
    generated = {
        "result": (
            "First result is summarized in Figure~\\ref{fig:a}.\n\n"
            "Second result is summarized in Figure~\\ref{fig:b}."
        )
    }

    ensured = ensure_figures_defined(generated, plan, figures)

    assert (
        "First result is summarized in Figure~\\ref{fig:a}.\n\n"
        "\\begin{figure}[tbp]"
    ) in ensured["result"]
    assert (
        "\\label{fig:a}\n\\end{figure}\n\n"
        "Second result is summarized in Figure~\\ref{fig:b}."
    ) in ensured["result"]
    assert (
        "Second result is summarized in Figure~\\ref{fig:b}.\n\n"
        "\\begin{figure}[tbp]"
    ) in ensured["result"]


def test_assigned_figure_requires_label_based_body_reference() -> None:
    plan = SimpleNamespace(sections=[_section("method", ["fig:arch"])])
    figures = [FigureSpec(id="fig:arch", caption="Architecture")]
    generated = {
        "method": (
            "The method is described here.\n\n"
            "\\begin{figure}[tbp]\\centering\\includegraphics{fig:arch}"
            "\\caption{Architecture}\\label{fig:arch}\\end{figure}"
        )
    }

    errors = validate_assigned_figure_labels_and_refs(generated, plan, figures)

    assert any("without a generated label-based prose reference" in err for err in errors)


def test_hardcoded_figure_reference_repairs_only_unique_same_section_owner() -> None:
    plan = SimpleNamespace(sections=[_section("method", ["fig:arch"])])
    generated = {"method": "The pipeline is summarized in Figure 1."}

    repaired, errors = repair_hardcoded_figure_references(generated, plan)

    assert errors == []
    assert "Figure~\\ref{fig:arch}" in repaired["method"]


def test_hardcoded_figure_reference_without_unique_owner_is_removed() -> None:
    plan = SimpleNamespace(sections=[_section("result", ["fig:a", "fig:b"])])
    generated = {"result": "The outcomes are shown in Figure 1. The trend remains robust."}

    repaired, errors = repair_hardcoded_figure_references(generated, plan)

    assert errors == []
    assert "Figure 1" not in repaired["result"]
    assert "The trend remains robust." in repaired["result"]


def test_parenthetical_see_hardcoded_figure_reference_without_owner_is_removed() -> None:
    plan = SimpleNamespace(sections=[_section("introduction", [])])
    generated = {
        "introduction": (
            "The structural relationships between cognitive, social, and economic "
            "self-prioritization are visualized in our comparative framework (see Figure 1)."
        )
    }

    repaired, errors = repair_hardcoded_figure_references(generated, plan)

    assert errors == []
    assert "Figure 1" not in repaired["introduction"]
    assert "comparative framework." in repaired["introduction"]


def test_unowned_in_figure_number_clause_is_removed() -> None:
    plan = SimpleNamespace(sections=[_section("related_work", [])])
    generated = {
        "related_work": (
            "The degree to which LLMs exhibit these tendencies is visually summarized "
            "in the comparative mapping of human-agent heuristic alignment in Figure 2, "
            "often utilizing large-scale synthetic datasets."
        )
    }

    repaired, errors = repair_hardcoded_figure_references(generated, plan)

    assert errors == []
    assert "Figure 2" not in repaired["related_work"]
    assert "heuristic alignment, often utilizing" in repaired["related_work"]


def test_unowned_table_and_hardcoded_figure_pair_keeps_table_reference() -> None:
    plan = SimpleNamespace(sections=[_section("discussion", [])])
    generated = {
        "discussion": (
            "The extreme positive skew documented in the response distributions, "
            "as shown in Table 1 and Figure 2, suggests a mechanical origin."
        )
    }

    repaired, errors = repair_hardcoded_figure_references(generated, plan)

    assert errors == []
    assert "Figure 2" not in repaired["discussion"]
    assert "Table 1" in repaired["discussion"]


def test_non_owner_assigned_figure_reference_is_removed_from_intro() -> None:
    plan = SimpleNamespace(
        sections=[
            _section("introduction", []),
            _section("result", ["fig:summary"]),
        ]
    )
    generated = {
        "introduction": (
            "This study evaluates the artificial self, as illustrated in "
            "\\cref{fig:summary} \\cite{qi2025selfbias}."
        ),
        "result": "The result is summarized in Figure~\\ref{fig:summary}.",
    }

    repaired, errors = repair_non_owner_figure_references(generated, plan)

    assert errors == []
    assert "fig:summary" not in repaired["introduction"]
    assert "\\cite{qi2025selfbias}" in repaired["introduction"]
    assert "Figure~\\ref{fig:summary}" in repaired["result"]


def test_float_markers_resolve_only_inside_owner_section() -> None:
    plan = SimpleNamespace(
        sections=[
            _section("related_work", []),
            _section("method", ["fig:arch"]),
            _section("result", ["fig:summary"]),
        ]
    )
    generated = {
        "related_work": "This transition is illustrated by [FLOAT:fig:summary].",
        "method": "The architecture is shown in [FLOAT:fig:arch].",
        "result": "The result distribution is captured in [FLOAT:fig:summary].",
    }

    repaired, errors = repair_float_markers(generated, plan)

    assert errors == []
    assert "[FLOAT:" not in repaired["related_work"]
    assert "Figure~\\ref{fig:arch}" in repaired["method"]
    assert "Figure~\\ref{fig:summary}" in repaired["result"]


def test_unresolved_float_marker_is_reported_by_figure_contract_validation() -> None:
    plan = SimpleNamespace(sections=[_section("result", [])])
    generated = {"result": "The result is shown in [FLOAT:fig:missing]."}

    errors = validate_assigned_figure_labels_and_refs(generated, plan, [])

    assert any("unresolved FLOAT marker" in err for err in errors)


def test_future_section_figure_evidence_is_hidden_from_paragraph_writer() -> None:
    dag = EvidenceDAG()
    dag.add_claim(ClaimNode(node_id="CLM001", node_type=ClaimNodeType.CONTEXT, statement="Intro claim"))
    dag.add_evidence(
        EvidenceNode(
            node_id="FIG001",
            node_type=EvidenceNodeType.FIGURE,
            content="Result-only summary figure.",
            source_path="fig:summary",
            metadata={"section": "result"},
        )
    )
    dag.add_evidence(
        EvidenceNode(
            node_id="LIT001",
            node_type=EvidenceNodeType.LITERATURE,
            content="Relevant literature evidence.",
            source_path="qi2025selfbias",
        )
    )
    dag.add_edge(DAGEdge(source_id="FIG001", target_id="CLM001", edge_type=EdgeType.SUPPORTS, is_bound=True))
    dag.add_edge(DAGEdge(source_id="LIT001", target_id="CLM001", edge_type=EdgeType.SUPPORTS, is_bound=True))
    para = SimpleNamespace(claim_id="CLM001", references_to_cite=[], figures_to_reference=[])

    inputs = prepare_paragraph_generation_inputs(
        para=para,
        evidence_dag=dag,
        writer_valid_keys=["qi2025selfbias"],
        section_type="introduction",
    )

    assert inputs["evidence_snippets"] == ["Relevant literature evidence."]
    assert "FIG001" not in inputs["evidence_snippet_map"]


def test_research_context_hides_non_owner_figure_binding_labels() -> None:
    dag = EvidenceDAG()
    dag.add_claim(
        ClaimNode(
            node_id="CLM001",
            node_type=ClaimNodeType.CONTEXT,
            statement="Intro claim",
            section_scope=["introduction"],
        )
    )
    dag.add_evidence(
        EvidenceNode(
            node_id="FIG001",
            node_type=EvidenceNodeType.FIGURE,
            content="Result-only summary figure.",
            source_path="fig:summary",
            metadata={"section": "result"},
        )
    )
    dag.add_edge(DAGEdge(source_id="FIG001", target_id="CLM001", edge_type=EdgeType.SUPPORTS, is_bound=True))

    prompt_context = format_research_context_for_prompt({}, "introduction", evidence_dag=dag)

    assert "fig:summary" not in prompt_context
    assert "UNSUPPORTED" in prompt_context


def test_placeholder_figure_reference_without_owner_is_removed() -> None:
    plan = SimpleNamespace(sections=[_section("method", [])])
    generated = {
        "method": (
            "The procedural flow for these integrated assessments is illustrated in Figure [X], "
            "which details the prompt engineering strategy."
        )
    }

    repaired, errors = repair_hardcoded_figure_references(generated, plan)

    assert errors == []
    assert "Figure [X]" not in repaired["method"]
    assert "details the prompt engineering strategy" in repaired["method"]


def test_misplaced_figure_does_not_suppress_owner_section_insertion() -> None:
    plan = SimpleNamespace(sections=[_section("method", ["fig:arch"]), _section("result", [])])
    figures = [FigureSpec(id="fig:arch", caption="Architecture")]
    generated = {
        "method": "Method text with Figure~\\ref{fig:arch}.",
        "result": (
            "Result text.\n\n"
            "\\begin{figure}[tbp]\\centering\\includegraphics{fig:arch}"
            "\\caption{Architecture}\\label{fig:arch}\\end{figure}"
        ),
    }

    normalized = enforce_figure_placement(generated, {"fig:arch": "method"})
    ensured = ensure_figures_defined(normalized, plan, figures)

    assert "\\label{fig:arch}" in ensured["method"]
    assert "\\label{fig:arch}" not in ensured["result"]


def test_missing_figure_injection_adds_label_based_body_reference() -> None:
    plan = SimpleNamespace(sections=[_section("result", ["fig:summary"])])
    figures = [FigureSpec(id="fig:summary", caption="Four-Paradigm Summary")]
    generated = {"result": "The result section summarizes the measured bias patterns."}

    ensured = ensure_figures_defined(generated, plan, figures)

    assert "Figure~\\ref{fig:summary}" in ensured["result"]
    assert "\\label{fig:summary}" in ensured["result"]
    assert validate_assigned_figure_labels_and_refs(ensured, plan, figures) == []


def test_double_column_single_column_figure_rejects_textwidth() -> None:
    plan = SimpleNamespace(sections=[_section("result", ["fig:wide"])], wide_figures=["fig:wide"])
    figures = [FigureSpec(id="fig:wide", caption="Wide result", wide=True)]
    generated = {
        "result": (
            "Figure~\\ref{fig:wide} summarizes results.\n\n"
            "\\begin{figure}[tbp]\\centering"
            "\\includegraphics[width=0.92\\textwidth]{fig:wide}"
            "\\caption{Wide result}\\label{fig:wide}\\end{figure}"
        )
    }

    errors = validate_figure_layout_contract(
        generated,
        plan,
        figures,
        column_format="double",
    )

    assert any("single-column figure with text-width" in err for err in errors)


def test_layout_contract_sees_placement_qualified_figure_blocks() -> None:
    plan = SimpleNamespace(sections=[_section("result", ["fig:wide"])], wide_figures=["fig:wide"])
    figures = [FigureSpec(id="fig:wide", caption="Wide result", wide=True)]
    generated = {
        "result": (
            "Figure~\\ref{fig:wide} summarizes results.\n\n"
            "\\begin{figure}[tbp]\n"
            "\\centering\n"
            "\\includegraphics[width=0.92\\textwidth]{fig:wide}\n"
            "\\caption{Wide result}\\label{fig:wide}\n"
            "\\end{figure}"
        )
    }

    errors = validate_figure_layout_contract(
        generated,
        plan,
        figures,
        column_format="double",
    )

    assert any("single-column figure with text-width" in err for err in errors)


def test_existing_assigned_figure_block_is_rewritten_deterministically() -> None:
    plan = SimpleNamespace(sections=[_section("method", ["fig:arch"])])
    figures = [FigureSpec(id="fig:arch", caption="Architecture")]
    generated = {
        "method": (
            "Figure~\\ref{fig:arch} summarizes the architecture.\n\n"
            "\\begin{figure}[tbp]\n"
            "\\centering\n"
            "\\includegraphics[width=0.92\\textwidth]{fig:arch}\n"
            "\\caption{Writer supplied caption}\\label{fig:arch}\n"
            "\\end{figure}"
        )
    }

    ensured = ensure_figures_defined(generated, plan, figures)

    assert ensured["method"].count("\\label{fig:arch}") == 1
    assert "width=0.82\\linewidth" in ensured["method"]
    assert "0.92\\textwidth" not in ensured["method"]
    assert "Writer supplied caption" not in ensured["method"]


def test_single_column_missing_figure_injection_uses_column_safe_env() -> None:
    plan = SimpleNamespace(sections=[_section("result", ["fig:summary"])], wide_figures=["fig:summary"])
    figures = [FigureSpec(id="fig:summary", caption="Summary", wide=True)]
    generated = {"result": "Figure~\\ref{fig:summary} summarizes the result."}

    ensured = ensure_figures_defined(generated, plan, figures, column_format="single")

    assert "\\begin{figure*}" not in ensured["result"]
    assert "width=0.82\\linewidth" in ensured["result"]
    assert validate_figure_layout_contract(ensured, plan, figures, column_format="single") == []


def test_double_column_missing_wide_figure_injection_uses_figure_star() -> None:
    plan = SimpleNamespace(sections=[_section("result", ["fig:summary"])], wide_figures=["fig:summary"])
    figures = [FigureSpec(id="fig:summary", caption="Summary")]
    generated = {"result": "Figure~\\ref{fig:summary} summarizes the result."}

    ensured = ensure_figures_defined(generated, plan, figures, column_format="double")

    assert "\\begin{figure*}[tbp]" in ensured["result"]
    assert "\\end{figure*}" in ensured["result"]
    assert "width=0.92\\textwidth" in ensured["result"]
    assert validate_figure_layout_contract(ensured, plan, figures, column_format="double") == []


def test_template_analyzer_detects_twocolumn_after_begin_document() -> None:
    guide = TemplateAnalyzer.analyze_preamble(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\twocolumn[\n"
        "\\title{Example}\n"
        "]\n"
    )

    assert guide.column_format == "double"


def test_overflow_blocks_figure_appendix_moves() -> None:
    manager = OverflowManager()
    generated_sections = {
        "result": "\\begin{figure}\\includegraphics{fig1}\\label{fig:one}\\end{figure}",
    }
    section_order = ["result", "conclusion"]
    actions = [
        StructuralAction(action_type="create_appendix"),
        StructuralAction(action_type="move_figure", target_id="fig:one", section="result"),
    ]

    manager.execute_structural_actions(actions, generated_sections, section_order)

    assert "\\label{fig:one}" in generated_sections["result"]
    assert "appendix" not in generated_sections or "fig:one" not in generated_sections["appendix"]


def test_figure_conversion_uses_derived_path_without_mutating_source(tmp_path) -> None:
    source = tmp_path / "source.bmp"
    Image.new("RGB", (8, 8), color="white").save(source)
    metadata = PaperMetaData(
        title="T",
        idea_hypothesis="I",
        method="M",
        data="D",
        experiments="E",
        references=[],
        materials_root=str(tmp_path),
        figures=[FigureSpec(id="fig:source", caption="Source", file_path="source.bmp")],
    )

    converted = convert_figures_for_latex(metadata)

    fig = metadata.figures[0]
    assert converted == 1
    assert fig.file_path == "source.bmp"
    assert fig.derived_file_path
    assert (tmp_path / fig.derived_file_path).exists()
    assert not (tmp_path / "source.pdf").exists()


def test_contextless_figure_page_warning_is_warning_only(tmp_path, monkeypatch) -> None:
    pdf_path = tmp_path / "main.pdf"
    pdf_path.write_bytes(b"%PDF-FAKE")
    (tmp_path / "main.aux").write_text(
        "\\newlabel{fig:alone}{{1}{2}{Caption}{figure.1}{}}\n",
        encoding="utf-8",
    )

    class FakePage:
        def __init__(self, text: str):
            self._text = text

        def get_text(self, _kind: str) -> str:
            return self._text

    class FakeDoc:
        def __init__(self):
            self.pages = [
                FakePage("Substantive body context before the figure."),
                FakePage("Figure 1. Four-Paradigm Summary 7"),
            ]

        def __len__(self) -> int:
            return len(self.pages)

        def __getitem__(self, index: int) -> FakePage:
            return self.pages[index]

        def close(self) -> None:
            return None

    fake_fitz = SimpleNamespace(open=lambda _path: FakeDoc())
    monkeypatch.setitem(sys.modules, "fitz", fake_fitz)

    warnings = detect_contextless_figure_pages(
        pdf_path=str(pdf_path),
        latex_dir=str(tmp_path),
        figure_ids=["fig:alone"],
    )

    assert warnings == [
        "Figure 'fig:alone' appears on page 2 with little surrounding body-text context."
    ]
