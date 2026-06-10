"""
Section generation helpers for MetaDataAgent.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ..shared.code_context import format_code_context_for_prompt
from ..shared.prompt_compiler import (
    compile_body_section_prompt,
    compile_introduction_prompt,
    compile_synthesis_prompt,
)
from ..shared.reference_pool import ReferencePool
from ..shared.session_memory import SessionMemory
from .models import FigureSpec, PaperMetaData, SectionResult, TableSpec


def _figures_visible_to_section(
    figures: Optional[List[FigureSpec]],
    section_type: str,
) -> List[FigureSpec]:
    """Expose assigned figures only to their owner section during writing."""
    visible: List[FigureSpec] = []
    for fig in figures or []:
        owner = str(getattr(fig, "section", "") or "")
        if not owner or owner == section_type:
            visible.append(fig)
    return visible


def build_writer_valid_keys(
    section_plan,
    ref_pool: ReferencePool,
) -> List[str]:
    section_type = getattr(section_plan, "section_type", None) if section_plan else None
    allowed = ref_pool.citable_keys(section_type)
    section_keys = section_plan.assigned_refs if section_plan and section_plan.assigned_refs else list(allowed)
    selected_keys = (
        section_plan.budget_selected_refs
        if section_plan and section_plan.budget_selected_refs
        else section_keys
    )
    return [key for key in dict.fromkeys(list(selected_keys)) if key in allowed]


def append_prompt_trace(
    prompt_traces: Optional[List[Dict[str, Any]]],
    *,
    section_type: str,
    prompt: str,
    code_context_used: bool,
    research_context_used: bool = False,
    runtime_evidence: Optional[List[Dict[str, Any]]] = None,
) -> None:
    if prompt_traces is None:
        return
    prompt_traces.append(
        {
            "section_type": section_type,
            "phase": "generation",
            "code_context_used": code_context_used,
            "research_context_used": research_context_used,
            "runtime_evidence": runtime_evidence or [],
            "prompt": prompt,
        }
    )


def build_section_result(
    *,
    section_type: str,
    section_title: str,
    content: str,
) -> SectionResult:
    return SectionResult(
        section_type=section_type,
        section_title=section_title,
        status="ok",
        latex_content=content,
        word_count=len(content.split()),
    )


def sanitize_synthesis_content(
    section_type: str,
    content: str,
) -> str:
    if section_type not in ("abstract", "conclusion"):
        return content
    content = re.sub(r"~?\\cite\{[^}]*\}", "", content)
    content = re.sub(
        r"(?:Figure|Fig\.|Table|Tab\.|Section|Sec\.|Equation|Eq\.)~?\\ref\{[^}]*\}",
        "",
        content,
    )
    content = re.sub(r"~?\\ref\{[^}]*\}", "", content)
    content = re.sub(r"\[CITE:[^\]]*\]", "", content)
    content = re.sub(r"\[FLOAT:[^\]]*\]", "", content)
    content = re.sub(r"\(\s*[,;]?\s*\)", "", content)
    content = re.sub(r"  +", " ", content)
    return content


async def generate_introduction_section(
    *,
    metadata: PaperMetaData,
    ref_pool: ReferencePool,
    section_plan,
    figures: Optional[List[FigureSpec]],
    tables: Optional[List[TableSpec]],
    code_context: Optional[Dict[str, Any]],
    research_context: Optional[Dict[str, Any]],
    prompt_traces: Optional[List[Dict[str, Any]]],
    memory: Optional[SessionMemory],
    evidence_dag,
    template_guide,
    exemplar_guidance: Optional[str],
    emitter,
    tools_config,
    retrieve_runtime_code_evidence_fn,
    format_research_context_for_prompt_fn,
    get_active_skills_fn,
    generate_section_decomposed_fn,
    effective_style_guide: Optional[str] = None,
) -> SectionResult:
    style_guide = effective_style_guide or metadata.style_guide
    intro_runtime_evidence = retrieve_runtime_code_evidence_fn(
        code_context=code_context,
        section_type="introduction",
        metadata=metadata,
        top_k=2,
    )
    intro_code_context = format_code_context_for_prompt(
        context=code_context,
        section_type="introduction",
        retrieved_evidence=intro_runtime_evidence,
        top_k=4,
    )
    intro_research_context = format_research_context_for_prompt_fn(
        research_context=research_context,
        section_type="introduction",
        evidence_dag=evidence_dag,
    )
    prompt = compile_introduction_prompt(
        paper_title=metadata.title,
        idea_hypothesis=metadata.idea_hypothesis,
        method_summary=metadata.method,
        data_summary=metadata.data,
        experiments_summary=metadata.experiments,
        references=ref_pool.citable_refs("introduction"),
        style_guide=style_guide,
        section_plan=section_plan,
        figures=_figures_visible_to_section(figures, "introduction"),
        tables=tables,
        active_skills=get_active_skills_fn("introduction", style_guide),
        code_context=intro_code_context,
        research_context=intro_research_context,
        enable_structure_contract=bool(
            tools_config is None
            or getattr(tools_config, "writer_structure_contract_enabled", True)
        ),
        template_guide=template_guide,
        exemplar_guidance=exemplar_guidance or None,
    )
    append_prompt_trace(
        prompt_traces,
        section_type="introduction",
        prompt=prompt,
        code_context_used=bool(intro_code_context),
        research_context_used=bool(intro_research_context),
        runtime_evidence=intro_runtime_evidence,
    )

    writer_valid_keys = build_writer_valid_keys(section_plan, ref_pool)
    section_title = section_plan.section_title if section_plan else "Introduction"
    content = await generate_section_decomposed_fn(
        section_type="introduction",
        section_plan=section_plan,
        writer_valid_keys=writer_valid_keys,
        section_title_str=section_title,
        evidence_dag=evidence_dag,
        memory=memory,
        emitter=emitter,
        template_guide=template_guide,
        exemplar_guidance=exemplar_guidance,
    )
    if not content.strip():
        return SectionResult(
            section_type="introduction",
            section_title=section_title,
            status="error",
            error="Writer returned empty introduction content",
        )
    return build_section_result(
        section_type="introduction",
        section_title=section_title,
        content=content,
    )


async def generate_body_section(
    *,
    section_type: str,
    metadata: PaperMetaData,
    intro_context: str,
    contributions: List[str],
    ref_pool: ReferencePool,
    section_plan,
    figures: Optional[List[FigureSpec]],
    tables: Optional[List[TableSpec]],
    converted_tables: Optional[Dict[str, str]],
    code_context: Optional[Dict[str, Any]],
    research_context: Optional[Dict[str, Any]],
    prompt_traces: Optional[List[Dict[str, Any]]],
    memory: Optional[SessionMemory],
    evidence_dag,
    template_guide,
    emitter,
    exemplar_guidance: Optional[str],
    tools_config,
    retrieve_runtime_code_evidence_fn,
    format_research_context_for_prompt_fn,
    get_active_skills_fn,
    generate_section_decomposed_fn,
    effective_style_guide: Optional[str] = None,
) -> SectionResult:
    style_guide = effective_style_guide or metadata.style_guide
    section_title = (
        section_plan.section_title
        if section_plan and section_plan.section_title
        else section_type.replace("_", " ").title()
    )
    if section_plan and section_plan.content_sources:
        sources = section_plan.content_sources
    else:
        from .models import BODY_SECTION_SOURCES

        sources = BODY_SECTION_SOURCES.get(section_type, [])

    content_parts = []
    for source in sources:
        if source == "references":
            continue
        value = getattr(metadata, source, "")
        if value:
            content_parts.append(f"### {source.title()}\n{value}")
    metadata_content = "\n\n".join(content_parts) if content_parts else metadata.method

    memory_context = memory.get_writing_context(section_type) if memory else ""
    runtime_evidence = retrieve_runtime_code_evidence_fn(
        code_context=code_context,
        section_type=section_type,
        metadata=metadata,
        contributions=contributions,
        top_k=3,
    )
    section_code_context = format_code_context_for_prompt(
        context=code_context,
        section_type=section_type,
        retrieved_evidence=runtime_evidence,
        top_k=6,
    )
    section_research_context = format_research_context_for_prompt_fn(
        research_context=research_context,
        section_type=section_type,
        evidence_dag=evidence_dag,
    )
    prompt = compile_body_section_prompt(
        section_type=section_type,
        metadata_content=metadata_content,
        intro_context=intro_context,
        contributions=contributions,
        references=ref_pool.citable_refs(section_type),
        style_guide=style_guide,
        section_plan=section_plan,
        figures=_figures_visible_to_section(figures, section_type),
        tables=tables,
        converted_tables=converted_tables,
        active_skills=get_active_skills_fn(section_type, style_guide),
        memory_context=memory_context,
        code_context=section_code_context,
        research_context=section_research_context,
        enable_structure_contract=bool(
            tools_config is None
            or getattr(tools_config, "writer_structure_contract_enabled", True)
        ),
        template_guide=template_guide,
        exemplar_guidance=exemplar_guidance or None,
    )
    append_prompt_trace(
        prompt_traces,
        section_type=section_type,
        prompt=prompt,
        code_context_used=bool(section_code_context),
        research_context_used=bool(section_research_context),
        runtime_evidence=runtime_evidence,
    )

    writer_valid_keys = build_writer_valid_keys(section_plan, ref_pool)
    content = await generate_section_decomposed_fn(
        section_type=section_type,
        section_plan=section_plan,
        writer_valid_keys=writer_valid_keys,
        section_title_str=section_title,
        figures=_figures_visible_to_section(figures, section_type),
        evidence_dag=evidence_dag,
        memory=memory,
        emitter=emitter,
        template_guide=template_guide,
        exemplar_guidance=exemplar_guidance,
    )
    final_title = section_plan.section_title if section_plan and section_plan.section_title else {
        "related_work": "Related Work",
        "method": "Methodology",
        "experiment": "Experiments",
        "result": "Results",
        "discussion": "Discussion",
    }.get(section_type, section_type.title())
    return build_section_result(
        section_type=section_type,
        section_title=final_title,
        content=content,
    )


async def generate_synthesis_section(
    *,
    section_type: str,
    paper_title: str,
    prior_sections: Dict[str, str],
    contributions: List[str],
    style_guide: Optional[str],
    section_plan,
    prompt_traces: Optional[List[Dict[str, Any]]],
    memory: Optional[SessionMemory],
    template_guide,
    exemplar_guidance: Optional[str],
    writer,
    get_active_skills_fn,
) -> SectionResult:
    memory_context = memory.get_cross_section_summary() if memory else ""
    prompt = compile_synthesis_prompt(
        section_type=section_type,
        paper_title=paper_title,
        prior_sections=prior_sections,
        key_contributions=contributions,
        style_guide=style_guide,
        section_plan=section_plan,
        active_skills=get_active_skills_fn(section_type, style_guide),
        memory_context=memory_context,
        template_guide=template_guide,
        exemplar_guidance=exemplar_guidance or None,
    )
    append_prompt_trace(
        prompt_traces,
        section_type=section_type,
        prompt=prompt,
        code_context_used=False,
        research_context_used=False,
        runtime_evidence=[],
    )
    core_result = await writer.generate_core_content(
        core_prompt=prompt,
        section_type=section_type,
        paragraph_index=0,
    )
    content = sanitize_synthesis_content(section_type, core_result.raw_latex)
    final_title = (
        section_plan.section_title
        if section_plan and section_plan.section_title
        else ("Abstract" if section_type == "abstract" else "Conclusion")
    )
    return build_section_result(
        section_type=section_type,
        section_title=final_title,
        content=content,
    )
