import pytest
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

from experiments._ignored_legacy.generate_one import _resolve_direct_metadata_paths
from src.agents.metadata_agent.models import PaperMetaData, TableSpec
from src.agents.metadata_agent.metadata_utils import validate_file_paths
from src.agents.metadata_agent.assembly_helper import validate_and_merge_new_references
from src.agents.metadata_agent.citation_grounding import (
    CitationGroundingCoordinator,
    escalate_plan_review_citation_findings,
)
from src.agents.metadata_agent.decomposed_helper import prepare_paragraph_generation_inputs
from src.agents.metadata_agent.section_generation import build_writer_valid_keys
from src.agents.planner_agent.planner_discovery import (
    filter_papers_by_relevance,
    generate_search_queries,
)
from src.agents.planner_agent.models import (
    PaperPlan,
    ParagraphPlan,
    PlanReviewSeverity,
    SectionPlan,
)
from src.agents.planner_agent.planner_fact_lock import (
    apply_canonical_fact_lock,
    build_canonical_fact_lock,
)
from src.agents.planner_agent.planner_query_policy import build_seed_queries
from src.agents.planner_agent.planner_query_policy import passes_query_quality_gate
from src.agents.planner_agent.planner_references import discover_references
from src.agents.shared.asset_paths import resolve_asset_path
from src.agents.shared.table_converter import _read_table_content
from src.agents.shared.reference_pool import ReferencePool


class _SectionPlan:
    section_type = "related_work"
    assigned_refs = ["core2024", "noise2024", "vetted2024"]
    budget_selected_refs = ["core2024", "vetted2024"]
    budget_reserve_refs = ["reserve2024"]


class _Response:
    def __init__(self, content):
        self.choices = [type("Choice", (), {"message": type("Msg", (), {"content": content})()})()]


class _Completions:
    def __init__(self, content=None, exc=None):
        self.content = content
        self.exc = exc

    async def create(self, **kwargs):
        if self.exc:
            raise self.exc
        return _Response(self.content)


class _Client:
    def __init__(self, content=None, exc=None):
        self.chat = type("Chat", (), {"completions": _Completions(content, exc)})()


class _SearchResult:
    success = True

    def __init__(self, papers):
        self.data = {"papers": papers}


class _SearchTool:
    def __init__(self, papers):
        self.papers = papers

    async def execute(self, **kwargs):
        return _SearchResult(self.papers)


def _pool():
    pool = ReferencePool(["@article{core2024, title={Core Paper}, author={A}, year={2024}}"])
    pool.add_discovered(
        "noise2024",
        "@article{noise2024, title={Unrelated Neighbor}, author={B}, year={2024}}",
        source="landscape_discovery",
    )
    pool.add_discovered(
        "vetted2024",
        "@article{vetted2024, title={Relevant Study}, author={C}, year={2024}}",
        source="planner_discovery",
        validation={
            "status": "vetted",
            "exportable": True,
            "reason": "Supports related_work claim.",
            "provenance": "test",
            "support_tags": ["related_work"],
        },
    )
    return pool


def test_direct_metadata_paths_prefer_materials_root(tmp_path):
    metadata_dir = tmp_path / "metadata"
    materials_root = tmp_path / "materials"
    metadata_dir.mkdir()
    (materials_root / "figures").mkdir(parents=True)
    (materials_root / "tables").mkdir(parents=True)
    (materials_root / "figures" / "f.png").write_bytes(b"png")
    (materials_root / "tables" / "t.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    raw = {
        "materials_root": str(materials_root),
        "figures": [{"file_path": "figures/f.png"}],
        "tables": [{"file_path": "tables/t.csv"}],
    }

    resolved = _resolve_direct_metadata_paths(raw, base=metadata_dir, repo=tmp_path)

    assert resolved["figures"][0]["file_path"] == str(materials_root / "figures" / "f.png")
    assert resolved["tables"][0]["file_path"] == str(materials_root / "tables" / "t.csv")


def test_validation_and_table_reader_share_materials_root_precedence(tmp_path):
    metadata_dir = tmp_path / "metadata"
    materials_root = tmp_path / "materials"
    metadata_dir.mkdir()
    (metadata_dir / "tables").mkdir()
    (materials_root / "tables").mkdir(parents=True)
    (metadata_dir / "tables" / "t.csv").write_text("wrong\n", encoding="utf-8")
    (materials_root / "tables" / "t.csv").write_text("right\n", encoding="utf-8")

    table = TableSpec(id="tab:r", caption="R", file_path="tables/t.csv")
    metadata = PaperMetaData(
        title="T",
        idea_hypothesis="I",
        method="M",
        data="D",
        experiments="E",
        tables=[table],
        materials_root=str(materials_root),
    )

    assert validate_file_paths(metadata) == []
    assert (
        _read_table_content(
            table,
            base_path=str(materials_root),
            fallback_base_path=str(metadata_dir),
        )
        == "right\n"
    )


def test_shared_asset_resolver_handles_absolute_fallback_and_missing(tmp_path):
    materials_root = tmp_path / "materials"
    fallback = tmp_path / "fallback"
    materials_root.mkdir()
    fallback.mkdir()
    absolute_file = tmp_path / "absolute.csv"
    fallback_file = fallback / "table.csv"
    absolute_file.write_text("absolute\n", encoding="utf-8")
    fallback_file.write_text("fallback\n", encoding="utf-8")

    absolute = resolve_asset_path(str(absolute_file), materials_root=str(materials_root))
    resolved_fallback = resolve_asset_path(
        "table.csv",
        materials_root=str(materials_root),
        fallback_base=str(fallback),
    )
    missing = resolve_asset_path(
        "missing.csv",
        materials_root=str(materials_root),
        fallback_base=str(fallback),
    )

    assert absolute.exists is True
    assert absolute.resolved_path == str(absolute_file)
    assert resolved_fallback.exists is True
    assert resolved_fallback.resolved_path == str(fallback_file)
    assert missing.exists is False
    assert missing.resolved_path == str(materials_root / "missing.csv")
    assert missing.candidates == [
        str(materials_root / "missing.csv"),
        str(fallback / "missing.csv"),
    ]


def test_reference_pool_separates_known_citable_and_exportable_refs():
    pool = _pool()

    assert pool.known_keys == {"core2024", "noise2024", "vetted2024"}
    assert pool.valid_citation_keys == {"core2024", "vetted2024"}
    assert [ref["ref_id"] for ref in pool.exportable_refs()] == ["core2024", "vetted2024"]
    assert "noise2024" not in pool.to_bibtex()


def test_writer_valid_keys_drop_unvetted_and_wrong_section_refs():
    pool = _pool()
    keys = build_writer_valid_keys(_SectionPlan(), pool)

    assert keys == ["core2024", "vetted2024"]
    assert "reserve2024" not in keys


def test_plan_review_escalation_is_deterministic_and_excludes_false_positives():
    plan_review = {
        "final_status": "needs_revision",
        "issues": [
            {
                "severity": "major",
                "category": "related_work",
                "title": "Missing foundation references",
                "description": "The literature support is too thin.",
            },
            {
                "severity": "major",
                "category": "implementation",
                "title": "Support code path missing",
                "description": "Add technical support files for API query code.",
            },
        ],
    }

    findings = escalate_plan_review_citation_findings(plan_review, [])

    assert len(findings) == 1
    assert findings[0]["severity"] == "severe"
    assert findings[0]["issue"]["category"] == "related_work"


def test_citation_grounding_promotes_cited_reserve_before_export():
    pool = _pool()
    pool.add_discovered(
        "reserve2024",
        "@article{reserve2024, title={Reserve Relevant Study}, author={R}, year={2024}}",
        source="planner_discovery",
    )
    generated_sections = {
        "related_work": "A related work claim cites a reserve paper \\cite{reserve2024}."
    }
    sections_results = []

    audit = CitationGroundingCoordinator().run(
        ref_pool=pool,
        generated_sections=generated_sections,
        sections_results=sections_results,
        paper_plan=None,
        plan_review=None,
        plan_review_iterations=[],
        citation_budget_usage=[],
        memory=None,
        paper_dir=None,
    )

    assert audit.references_changed is True
    assert "reserve2024" in pool.valid_citation_keys
    assert "reserve2024" in pool.citable_keys("related_work")
    assert "reserve2024" not in pool.citable_keys("method")
    assert "reserve2024" in pool.to_bibtex()


def test_citation_grounding_audits_citealt_commands():
    pool = _pool()
    generated_sections = {
        "method": "A method claim uses an unsupported alternate citation \\citealt{unknown2024}."
    }

    audit = CitationGroundingCoordinator().run(
        ref_pool=pool,
        generated_sections=generated_sections,
        sections_results=[],
        paper_plan=None,
        plan_review=None,
        plan_review_iterations=[],
        citation_budget_usage=[],
        memory=None,
        paper_dir=None,
    )

    assert audit.records
    assert audit.records[0]["citation_key"] == "unknown2024"
    assert audit.unresolved_findings


def test_claim_to_abstract_support_does_not_equal_authorization():
    pool = ReferencePool(["@article{core2024, title={Core Paper}, author={A}, year={2024}}"])
    pool.add_discovered(
        "vetted2024",
        (
            "@article{vetted2024, title={LLM survey simulation}, author={C}, "
            "year={2024}, abstract={This paper evaluates large language models "
            "as simulated respondents in social science surveys.}}"
        ),
        source="planner_discovery",
        validation={
            "status": "vetted",
            "exportable": True,
            "reason": "Supports related work.",
            "provenance": "test",
            "support_tags": ["related_work"],
        },
    )
    generated_sections = {
        "related_work": (
            "LLM agents can simulate human survey respondents in social science "
            "settings \\cite{vetted2024}. A biological memory mechanism is also "
            "established here \\cite{vetted2024}."
        )
    }

    audit = CitationGroundingCoordinator().run(
        ref_pool=pool,
        generated_sections=generated_sections,
        sections_results=[],
        paper_plan=None,
        plan_review=None,
        plan_review_iterations=[],
        citation_budget_usage=[],
        memory=None,
        paper_dir=None,
    )

    verdicts = [record["support_verdict"] for record in audit.records]
    assert "supported" in verdicts or "weak_support" in verdicts
    assert "unsupported" in verdicts
    assert "vetted2024" in pool.citable_keys("related_work")


def test_decomposed_paragraph_inputs_do_not_reauthorize_filtered_refs():
    para = SimpleNamespace(
        claim_id=None,
        references_to_cite=["reserve2024", "core2024"],
        figures_to_reference=[],
        tables_to_reference=[],
        figure_usages=[],
    )

    inputs = prepare_paragraph_generation_inputs(
        para=para,
        evidence_dag=None,
        writer_valid_keys=["core2024"],
    )

    assert inputs["para_valid_refs"] == ["core2024"]
    assert inputs["valid_keys_set"] == {"core2024"}


def test_validate_and_merge_search_history_keeps_new_refs_uncitable_and_removes_citation():
    pool = _pool()
    content = "This claim cites search output \\cite{new2024} and core \\cite{core2024}."
    history = [
        {
            "role": "tool",
            "content": (
                '{"data":{"papers":[{"bibtex_key":"new2024"}],'
                '"bibtex":"@article{new2024, title={Search Result}, author={D}, year={2024}}"}}'
            ),
        }
    ]

    cleaned = validate_and_merge_new_references(
        content=content,
        msg_history=history,
        ref_pool=pool,
    )

    assert "new2024" in pool.known_keys
    assert "new2024" not in pool.valid_citation_keys
    assert "\\cite{new2024}" not in cleaned
    assert "\\cite{core2024}" in cleaned


@pytest.mark.asyncio
async def test_generate_search_queries_rejects_title_like_queries():
    title = "Self-Bias in LLM-Based Simulated Agents: A Multi-Perspective Study"
    client = _Client(
        '{"queries":["Self-Bias in LLM-Based Simulated Agents multi perspective study",'
        '"self-reference effect large language models evaluation"]}'
    )

    queries = await generate_search_queries(
        client=client,
        model_name="test",
        section_type="related_work",
        key_points=["self-reference effect and large language models"],
        existing_refs=[],
        paper_title=title,
        logger=type("Logger", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})(),
    )

    assert queries == ["self-reference effect large language models evaluation"]


def test_seed_queries_do_not_include_raw_title():
    title = "Self-Bias in LLM-Based Simulated Agents: A Multi-Perspective Study"

    queries = build_seed_queries(
        title=title,
        idea_hypothesis="LLM simulated agents reproduce self-reference effect and IAT patterns.",
        method="psychological survey simulation with generative agents",
        data="human survey response profiles",
        experiments="endowment effect self-enhancement implicit association test",
        max_queries=6,
    )

    assert queries
    assert title not in queries
    assert all("self-bias in llm-based simulated agents" not in q.lower() for q in queries)


def test_query_quality_gate_rejects_short_exact_title():
    assert (
        passes_query_quality_gate(
            "Deep Bias Model",
            title="Deep Bias Model",
            concept_anchors=["bias"],
        )
        is False
    )


@pytest.mark.asyncio
async def test_discovered_citable_refs_require_abstract_by_default(monkeypatch):
    from src.agents.planner_agent import planner_references

    papers = [
        {
            "bibtex_key": "noabstract2024",
            "bibtex": "@article{noabstract2024, title={LLM Agent Survey Bias}, author={A}, year={2024}}",
            "title": "LLM Agent Survey Bias",
            "year": 2024,
            "citation_count": 20,
        },
        {
            "bibtex_key": "abstract2024",
            "bibtex": (
                "@article{abstract2024, title={Self Reference Bias in LLM Agents}, "
                "author={B}, year={2024}, abstract={We evaluate self-reference "
                "bias in large language model simulated survey agents.}}"
            ),
            "title": "Self Reference Bias in LLM Agents",
            "abstract": "We evaluate self-reference bias in large language model simulated survey agents.",
            "year": 2024,
            "citation_count": 5,
        },
    ]
    monkeypatch.setattr(
        planner_references,
        "_build_search_tool",
        lambda cfg: _SearchTool(papers),
    )
    plan = PaperPlan(
        title="Self-Bias in LLM-Based Simulated Agents",
        sections=[
            SectionPlan(
                section_type="related_work",
                paragraphs=[
                    ParagraphPlan(
                        key_point="self-reference bias in large language model survey agents",
                        supporting_points=[],
                    )
                ],
                citation_budget={"target_refs": 3},
            )
        ],
        citation_strategy={"total_target": 3},
    )

    async def generate_queries(*args):
        return ["self reference bias large language model survey agents"]

    async def filter_relevance(**kwargs):
        return [
            {**papers[0], "ref_id": "noabstract2024", "relevance_score": 0.99},
            {**papers[1], "ref_id": "abstract2024", "relevance_score": 0.7},
        ]

    discovered = await discover_references(
        plan=plan,
        existing_ref_keys=[],
        paper_search_config={"planner_inter_round_delay_sec": 0},
        logger=type("Logger", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})(),
        generate_search_queries_fn=generate_queries,
        estimate_total_citations_fn=lambda **kwargs: 3,
        distribute_citations_topdown_fn=lambda **kwargs: {"related_work": 3},
        filter_papers_by_relevance_fn=filter_relevance,
    )

    selected = discovered["related_work"]
    assert [paper["ref_id"] for paper in selected] == ["abstract2024"]
    assert selected[0]["validation"]["status"] == "vetted"
    assert selected[0]["validation"]["exportable"] is True


@pytest.mark.asyncio
async def test_discovery_uses_fallback_queries_when_llm_returns_none(monkeypatch):
    from src.agents.planner_agent import planner_references

    paper = {
        "bibtex_key": "sre2025",
        "bibtex": "@article{sre2025, title={Self Reference Effect in LLM Agents}, author={A}, year={2025}}",
        "title": "Self Reference Effect in LLM Agents",
        "abstract": "We study self-reference effect in large language model agents.",
        "year": 2025,
        "citation_count": 12,
    }
    calls = []

    class SearchTool:
        async def execute(self, **kwargs):
            calls.append(kwargs)
            return _SearchResult([paper])

    monkeypatch.setattr(planner_references, "_build_search_tool", lambda cfg: SearchTool())
    plan = PaperPlan(
        title="Self-Bias in LLM-Based Simulated Agents",
        sections=[
            SectionPlan(
                section_type="related_work",
                paragraphs=[ParagraphPlan(key_point="self-reference effect in LLM agents")],
                citation_budget={"target_refs": 3},
            )
        ],
        citation_strategy={"total_target": 3},
    )

    async def generate_queries(*args):
        return []

    async def filter_relevance(**kwargs):
        return [{**kwargs["papers"][0], "relevance_score": 8}]

    discovered = await discover_references(
        plan=plan,
        existing_ref_keys=[],
        paper_search_config={"planner_inter_round_delay_sec": 0},
        logger=type("Logger", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})(),
        generate_search_queries_fn=generate_queries,
        estimate_total_citations_fn=lambda **kwargs: 3,
        distribute_citations_topdown_fn=lambda **kwargs: {"related_work": 3},
        filter_papers_by_relevance_fn=filter_relevance,
    )

    assert calls
    assert discovered["related_work"][0]["ref_id"] == "sre2025"


@pytest.mark.asyncio
async def test_discovery_allows_same_paper_to_support_multiple_sections(monkeypatch):
    from src.agents.planner_agent import planner_references

    paper = {
        "bibtex_key": "agent2025",
        "bibtex": "@article{agent2025, title={LLM Agents and Psychological Experiments}, author={A}, year={2025}}",
        "title": "LLM Agents and Psychological Experiments",
        "abstract": "We review LLM agents in social simulation and psychological experiments.",
        "year": 2025,
        "citation_count": 30,
    }
    monkeypatch.setattr(planner_references, "_build_search_tool", lambda cfg: _SearchTool([paper]))
    plan = PaperPlan(
        title="Self-Bias in LLM-Based Simulated Agents",
        sections=[
            SectionPlan(
                section_type="introduction",
                paragraphs=[ParagraphPlan(key_point="LLM agents social simulation")],
                citation_budget={"target_refs": 1},
            ),
            SectionPlan(
                section_type="related_work",
                paragraphs=[ParagraphPlan(key_point="LLM agents psychological experiments")],
                citation_budget={"target_refs": 1},
            ),
        ],
        citation_strategy={"total_target": 2},
    )

    async def generate_queries(section_type, *args):
        return [f"{section_type} LLM agents psychological experiments"]

    async def filter_relevance(**kwargs):
        return [{**kwargs["papers"][0], "relevance_score": 8}]

    discovered = await discover_references(
        plan=plan,
        existing_ref_keys=[],
        paper_search_config={"planner_inter_round_delay_sec": 0},
        logger=type("Logger", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})(),
        generate_search_queries_fn=generate_queries,
        estimate_total_citations_fn=lambda **kwargs: 2,
        distribute_citations_topdown_fn=lambda **kwargs: {"introduction": 1, "related_work": 1},
        filter_papers_by_relevance_fn=filter_relevance,
    )

    assert discovered["introduction"][0]["ref_id"] == "agent2025"
    assert discovered["related_work"][0]["ref_id"] == "agent2025"


def test_reference_pool_preserves_discovered_metadata_and_merges_support_tags():
    pool = ReferencePool([])
    paper = {
        "title": "LLM Agents and Psychological Experiments",
        "abstract": "We review LLM agents in social simulation and psychological experiments.",
        "venue": "Example Venue",
        "citation_count": 30,
    }
    validation_intro = {
        "status": "vetted",
        "exportable": True,
        "reason": "Relevant to introduction.",
        "provenance": "planner",
        "support_tags": ["introduction"],
    }
    validation_related = {
        "status": "vetted",
        "exportable": True,
        "reason": "Relevant to related work.",
        "provenance": "planner",
        "support_tags": ["related_work"],
    }

    assert pool.add_discovered(
        "agent2025",
        "@article{agent2025, title={LLM Agents}, author={A}, year={2025}}",
        validation=validation_intro,
        metadata=paper,
    )
    assert not pool.add_discovered(
        "agent2025",
        "@article{agent2025, title={LLM Agents}, author={A}, year={2025}}",
        validation=validation_related,
        metadata=paper,
    )

    ref = pool.get_ref("agent2025")
    assert ref["abstract"] == paper["abstract"]
    assert ref["venue"] == paper["venue"]
    assert set(ref["validation"]["support_tags"]) == {"introduction", "related_work"}


def test_canonical_fact_lock_restores_reference_year_and_records_issue():
    plan = PaperPlan(
        title="Canonical Title",
        sections=[
            SectionPlan(
                section_type="introduction",
                paragraphs=[
                    ParagraphPlan(
                        key_point="Qi et al. (2024) introduced the dataset.",
                        supporting_points=[],
                    )
                ],
            )
        ],
    )
    request = SimpleNamespace(
        references=[
            "@article{qi2025selfbias, title={A Comprehensive Dataset}, author={Qi and Lee}, year={2025}}"
        ],
        figures=[],
        tables=[],
    )
    lock = build_canonical_fact_lock(plan, request)
    revised = plan.model_copy(deep=True)
    revised.title = "Drifted Title"

    restored, issues = apply_canonical_fact_lock(revised, lock, iteration=1)

    assert restored.title == "Canonical Title"
    assert restored.sections[0].paragraphs[0].key_point == "Qi et al. (2025) introduced the dataset."
    assert issues
    assert issues[0].category == "fact_lock_conflict"
    assert issues[0].severity == PlanReviewSeverity.MINOR


def test_canonical_fact_lock_handles_noop_and_multiple_reference_years():
    plan = PaperPlan(
        title="Canonical Title",
        sections=[
            SectionPlan(
                section_type="related_work",
                paragraphs=[
                    ParagraphPlan(
                        key_point="Qi et al. (2025) and Smith et al., 2026 are relevant.",
                        supporting_points=[],
                    )
                ],
            )
        ],
    )
    request = SimpleNamespace(
        references=[
            "@article{qi2025selfbias, title={A Comprehensive Dataset}, author={Qi and Lee}, year={2025}}",
            "@article{smith2026agents, title={Agent Bias}, author={Smith and Doe}, year={2026}}",
        ],
        figures=[],
        tables=[],
    )
    lock = build_canonical_fact_lock(plan, request)

    restored, issues = apply_canonical_fact_lock(plan.model_copy(deep=True), lock, iteration=1)

    assert restored == plan
    assert issues == []


@pytest.mark.asyncio
async def test_filter_papers_by_relevance_fails_closed_on_llm_error():
    papers = [{"title": "Unverified", "bibtex": "@article{x}", "bibtex_key": "x"}]

    filtered = await filter_papers_by_relevance(
        client=_Client(exc=RuntimeError("bad json")),
        model_name="test",
        papers=papers,
        section_type="related_work",
        key_points=["self-reference effect"],
        paper_title="Paper",
        logger=type("Logger", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})(),
    )

    assert filtered == []
