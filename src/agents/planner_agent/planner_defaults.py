"""
Default-plan and section-metadata helpers for PlannerAgent.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .models import DEFAULT_EMPIRICAL_SECTIONS, PaperPlan, PaperType, SectionPlan


def extract_reference_keys(references: List[str]) -> List[str]:
    keys = []
    for ref in references:
        match = re.search(r"@\w+\{([^,]+)", ref)
        if match:
            keys.append(match.group(1).strip())
    return keys


def get_section_title(section_type: str) -> str:
    titles = {
        "abstract": "Abstract",
        "introduction": "Introduction",
        "related_work": "Related Work",
        "method": "Method",
        "experiment": "Experiments",
        "result": "Results",
        "discussion": "Discussion",
        "conclusion": "Conclusion",
    }
    return titles.get(section_type, section_type.replace("_", " ").title())


def get_default_sources(section_type: str) -> List[str]:
    mapping = {
        "introduction": ["idea_hypothesis", "method"],
        "related_work": ["idea_hypothesis"],
        "method": ["method"],
        "experiment": ["experiments", "data"],
        "result": ["experiments"],
        "discussion": ["experiments", "method"],
        "conclusion": ["idea_hypothesis", "experiments"],
        "abstract": ["idea_hypothesis", "method", "experiments"],
    }
    return mapping.get(section_type, [])


def get_dependencies(section_type: str) -> List[str]:
    deps = {
        "related_work": ["introduction"],
        "method": ["introduction"],
        "experiment": ["method"],
        "result": ["experiment"],
        "discussion": ["result"],
        "conclusion": ["introduction", "result"],
        "abstract": ["introduction", "conclusion"],
    }
    return deps.get(section_type, [])


def create_default_plan(
    request: Any,
    total_words: int,
    words_per_sentence: int,
    generate_default_paragraphs_fn,
) -> PaperPlan:
    total_sentences = total_words // words_per_sentence
    n_sections = len(DEFAULT_EMPIRICAL_SECTIONS)
    per_section_sents = max(3, total_sentences // max(1, n_sections))

    sections = []
    for order, section_type in enumerate(DEFAULT_EMPIRICAL_SECTIONS):
        paragraphs = generate_default_paragraphs_fn(section_type, per_section_sents, {})
        sections.append(
            SectionPlan(
                section_type=section_type,
                section_title=get_section_title(section_type),
                paragraphs=paragraphs,
                content_sources=get_default_sources(section_type),
                depends_on=get_dependencies(section_type),
                order=order,
            )
        )

    return PaperPlan(
        title=request.title,
        paper_type=PaperType.EMPIRICAL,
        sections=sections,
        contributions=[f"We propose {request.title}"],
    )
