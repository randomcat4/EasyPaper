"""
Figure/table placement and assignment helpers for PlannerAgent.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from ..shared.table_converter import normalize_caption
from .models import FigurePlacement, PaperPlan, SectionPlan, TablePlacement


def build_figure_placements(
    raw_figures: List[Dict[str, Any]],
    figure_analyses: Dict[str, Any],
) -> List[FigurePlacement]:
    placements = []
    for raw in raw_figures:
        if not isinstance(raw, dict):
            continue
        fig_id = raw.get("figure_id", "")
        if not fig_id:
            continue
        vlm = figure_analyses.get(fig_id)
        placements.append(
            FigurePlacement(
                figure_id=fig_id,
                semantic_role=getattr(vlm, "semantic_role", "") if vlm else raw.get("semantic_role", ""),
                message=getattr(vlm, "message", "") if vlm else raw.get("message", ""),
                is_wide=getattr(vlm, "is_wide", False) if vlm else raw.get("is_wide", False),
                position_hint=raw.get("position_hint", "mid"),
                caption_guidance=getattr(vlm, "caption_guidance", "") if vlm else raw.get("caption_guidance", ""),
            )
        )
    return placements


def build_table_placements(
    raw_tables: List[Dict[str, Any]],
    table_analyses: Dict[str, Any],
) -> List[TablePlacement]:
    placements = []
    for raw in raw_tables:
        if not isinstance(raw, dict):
            continue
        tbl_id = raw.get("table_id", "")
        if not tbl_id:
            continue
        vlm = table_analyses.get(tbl_id)
        placements.append(
            TablePlacement(
                table_id=tbl_id,
                semantic_role=getattr(vlm, "semantic_role", "") if vlm else raw.get("semantic_role", ""),
                message=getattr(vlm, "message", "") if vlm else raw.get("message", ""),
                is_wide=getattr(vlm, "is_wide", False) if vlm else raw.get("is_wide", False),
                position_hint=raw.get("position_hint", "mid"),
            )
        )
    return placements


def build_assignment_prompt(
    plan: Any,
    figures: Dict[str, Any],
    tables: Dict[str, Any],
    figure_analyses: Optional[Dict[str, Any]] = None,
    table_analyses: Optional[Dict[str, Any]] = None,
) -> str:
    fa = figure_analyses or {}
    ta = table_analyses or {}
    lines: List[str] = [
        "You are an academic paper layout expert.",
        "Assign each figure and table to the BEST section for its content.",
        "Match element semantics to section themes and paragraph key points.",
        "",
        "## Available Sections",
    ]
    for sec in plan.sections:
        title = getattr(sec, "section_title", "") or sec.section_type
        key_points = []
        for p in getattr(sec, "paragraphs", [])[:3]:
            kp = getattr(p, "key_point", "")
            if kp:
                key_points.append(kp)
        for sub in getattr(sec, "subsections", [])[:2]:
            for p in getattr(sub, "paragraphs", [])[:2]:
                kp = getattr(p, "key_point", "")
                if kp:
                    key_points.append(kp)
        kp_str = "; ".join(key_points) if key_points else "(no key points yet)"
        lines.append(f"- **{sec.section_type}** ({title}): {kp_str}")

    lines.append("")
    lines.append("## Elements to Assign")

    for fid, info in figures.items():
        raw_cap = getattr(info, "caption", "") if hasattr(info, "caption") else ""
        cap = normalize_caption(str(raw_cap or ""))
        desc = getattr(info, "description", "") if hasattr(info, "description") else ""
        vlm = fa.get(fid)
        vlm_bits = ""
        if vlm:
            role = getattr(vlm, "semantic_role", "") or ""
            msg = (getattr(vlm, "message", "") or "")[:240]
            sug = getattr(vlm, "suggested_section", "") or ""
            vlm_bits = f' vlm_role="{role}" vlm_summary="{msg}" vlm_suggested_section="{sug}"'
        lines.append(f'- {fid}: caption="{cap}", description="{desc}"{vlm_bits}')

    for tid, info in tables.items():
        raw_cap = getattr(info, "caption", "") if hasattr(info, "caption") else ""
        cap = normalize_caption(str(raw_cap or ""))
        desc = getattr(info, "description", "") if hasattr(info, "description") else ""
        vlm = ta.get(tid)
        vlm_bits = ""
        if vlm:
            role = getattr(vlm, "semantic_role", "") or ""
            msg = (getattr(vlm, "message", "") or "")[:240]
            sug = getattr(vlm, "suggested_section", "") or ""
            vlm_bits = f' vlm_role="{role}" vlm_summary="{msg}" vlm_suggested_section="{sug}"'
        lines.append(f'- {tid}: caption="{cap}", description="{desc}"{vlm_bits}')

    lines.append("")
    lines.append("## Rules")
    lines.append("- Performance/comparison tables -> result or experiment sections")
    lines.append("- Ablation tables -> analysis or result sections")
    lines.append("- Do NOT define result/performance/benchmark/ablation tables in introduction")
    lines.append("- Introduction may quote headline numbers or reference later-defined result tables")
    lines.append("- Architecture/method figures -> method section")
    lines.append("- Dataset/statistics tables -> experiment section")
    lines.append("- Spread elements evenly; max 3 per section")
    lines.append("- Use ONLY the section_type values listed above")
    lines.append("")
    lines.append("## Output")
    lines.append("Return a JSON object mapping element IDs to section_type values.")
    lines.append('Example: {"fig:arch": "method", "tab:results": "result"}')
    return "\n".join(lines)


def parse_element_assignment(
    llm_response: str,
    elements: Dict[str, Any],
    plan: Any,
    max_per_section: int = 3,
) -> Dict[str, str]:
    valid_types = {s.section_type for s in plan.sections}

    assignment: Dict[str, str] = {}
    try:
        parsed = json.loads(llm_response)
        if isinstance(parsed, dict):
            assignment = parsed
    except (json.JSONDecodeError, TypeError):
        pass

    section_counts: Dict[str, int] = {st: 0 for st in valid_types}
    result: Dict[str, str] = {}

    def _keyword_fallback(info: Any) -> str:
        text = (
            (getattr(info, "id", "") if hasattr(info, "id") else "")
            + " " + (getattr(info, "caption", "") if hasattr(info, "caption") else "")
            + " " + (getattr(info, "description", "") if hasattr(info, "description") else "")
        ).lower()

        hint_map = {
            "architecture": "method", "framework": "method",
            "pipeline": "method", "model": "method",
            "overview": "method",
            "performance": "result", "comparison": "result",
            "ablation": "result", "result": "result",
            "accuracy": "result", "benchmark": "result",
            "dataset": "experiment", "statistics": "experiment",
            "hyperparameter": "experiment", "setup": "experiment",
        }

        for sec in plan.sections:
            search_text = (sec.section_type + " " + getattr(sec, "section_title", "")).lower()
            for hint, target_type in hint_map.items():
                if hint in text and target_type in search_text:
                    if section_counts.get(sec.section_type, 0) < max_per_section:
                        return sec.section_type

        for hint, target_type in hint_map.items():
            if hint in text:
                for sec in plan.sections:
                    if sec.section_type == target_type and section_counts.get(target_type, 0) < max_per_section:
                        return target_type
                    similar = sec.section_type
                    if target_type in similar or similar in target_type:
                        if section_counts.get(similar, 0) < max_per_section:
                            return similar

        body = [s for s in plan.sections if s.section_type not in ("abstract", "conclusion")]
        for sec in body:
            if section_counts.get(sec.section_type, 0) < max_per_section:
                return sec.section_type
        return plan.sections[0].section_type if plan.sections else "method"

    for eid, info in elements.items():
        assigned_type = assignment.get(eid, "")
        if assigned_type in valid_types and section_counts.get(assigned_type, 0) < max_per_section:
            result[eid] = assigned_type
            section_counts[assigned_type] = section_counts.get(assigned_type, 0) + 1
        else:
            fb = _keyword_fallback(info)
            result[eid] = fb
            section_counts[fb] = section_counts.get(fb, 0) + 1

    return result


def assign_figures_to_sections(
    figures: List[Any],
    section_order: List[Dict[str, str]],
) -> Dict[str, str]:
    body_sections = [
        s["section_type"] for s in section_order
        if s["section_type"] not in ("abstract", "conclusion")
    ]
    first_body = body_sections[0] if body_sections else "introduction"

    base_to_sections: Dict[str, List[str]] = {}
    for st in body_sections:
        base = re.sub(r"_\d+$", "", st)
        base_to_sections.setdefault(base, []).append(st)

    assignment: Dict[str, str] = {}
    section_fig_count: Dict[str, int] = {s: 0 for s in body_sections}

    for fig in figures:
        fig_id = fig.id
        suggested = getattr(fig, "section", None) or ""
        assigned = False

        if suggested in body_sections:
            assignment[fig_id] = suggested
            section_fig_count[suggested] += 1
            assigned = True
        elif suggested:
            suggested_base = re.sub(r"_\d+$", "", suggested.lower())
            candidates = base_to_sections.get(suggested_base, [])
            if candidates:
                best = min(candidates, key=lambda s: section_fig_count[s])
                assignment[fig_id] = best
                section_fig_count[best] += 1
                assigned = True

        if not assigned:
            best = min(body_sections, key=lambda s: section_fig_count[s]) if body_sections else first_body
            assignment[fig_id] = best
            if best in section_fig_count:
                section_fig_count[best] += 1

    return assignment


def format_section_figure_info(
    figures: List[Any],
    analyses: Dict[str, Any],
    section_type: str,
    figure_assignment: Dict[str, str],
) -> str:
    if not figures:
        return "None provided"

    define_lines = []
    reference_lines = []

    for fig in figures:
        line = f"- {fig.id}: {fig.caption}"
        if fig.description:
            line += f" ({fig.description})"
        vlm = analyses.get(fig.id)
        if vlm:
            line += f" [VLM: role={getattr(vlm, 'semantic_role', '')}, message={getattr(vlm, 'message', '')}]"

        assigned_to = figure_assignment.get(fig.id)
        if assigned_to == section_type:
            define_lines.append(line)
        else:
            reference_lines.append(line)

    parts = []
    if define_lines:
        parts.append(
            "**DEFINE in this section** (include \\begin{figure}...\\end{figure}):\n"
            + "\n".join(define_lines)
        )
    if reference_lines:
        parts.append(
            "**REFERENCE ONLY** (use \\ref{fig:...}, do NOT create \\begin{figure}):\n"
            + "\n".join(reference_lines)
        )
    if not parts:
        return "None assigned to this section"
    return "\n\n".join(parts)


def format_figure_info(figures: List[Any], analyses: Dict[str, Any]) -> str:
    if not figures:
        return "None provided"
    lines = []
    for fig in figures:
        line = f"- {fig.id}: {fig.caption}"
        if fig.description:
            line += f" ({fig.description})"
        if fig.section:
            line += f" [suggested: {fig.section}]"
        vlm = analyses.get(fig.id)
        if vlm:
            line += f" [VLM: role={getattr(vlm, 'semantic_role', '')}, message={getattr(vlm, 'message', '')}]"
        lines.append(line)
    return "\n".join(lines)


def format_table_info(tables: List[Any], analyses: Dict[str, Any]) -> str:
    if not tables:
        return "None provided"
    lines = []
    for tbl in tables:
        line = f"- {tbl.id}: {tbl.caption}"
        if tbl.description:
            line += f" ({tbl.description})"
        if tbl.section:
            line += f" [suggested: {tbl.section}]"
        vlm = analyses.get(tbl.id)
        if vlm:
            line += f" [VLM: role={getattr(vlm, 'semantic_role', '')}, message={getattr(vlm, 'message', '')}]"
        lines.append(line)
    return "\n".join(lines)


def should_be_wide_figure(fig_info: Any, vlm_analysis: Optional[Any] = None) -> bool:
    if getattr(fig_info, "wide", False):
        return True
    if vlm_analysis is not None:
        return bool(getattr(vlm_analysis, "is_wide", False))
    path = getattr(fig_info, "file_path", "") or ""
    if path:
        try:
            from PIL import Image
        except ImportError:
            Image = None  # type: ignore[assignment,misc]
        if Image is not None:
            try:
                with Image.open(path) as im:
                    w, h = im.size
                if h > 0 and w > 0:
                    ratio = w / h
                    if ratio > 1.8:
                        return True
                    if ratio < 1.0:
                        return False
            except Exception:
                pass
    wide_keywords = [
        "comparison", "overview", "architecture", "pipeline",
        "framework", "full", "complete", "main", "overall",
        "workflow", "system",
    ]
    text = (
        (getattr(fig_info, "id", "") or "")
        + " " + (getattr(fig_info, "caption", "") or "")
        + " " + (getattr(fig_info, "description", "") or "")
    ).lower()
    return any(kw in text for kw in wide_keywords)


def should_be_wide_table(tbl_info: Any) -> bool:
    if getattr(tbl_info, "wide", False):
        return True
    wide_keywords = [
        "main", "comparison", "full", "complete", "all",
        "overall", "summary", "comprehensive",
    ]
    text = (
        (getattr(tbl_info, "id", "") or "")
        + " " + (getattr(tbl_info, "caption", "") or "")
        + " " + (getattr(tbl_info, "description", "") or "")
    ).lower()
    return any(kw in text for kw in wide_keywords)
