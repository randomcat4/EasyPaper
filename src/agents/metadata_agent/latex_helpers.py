"""
Stateless LaTeX and typesetter-support helpers for MetaDataAgent.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from .models import FigureSpec


def collect_figure_paths(
    figures: List["FigureSpec"],
    base_path: Optional[str] = None,
) -> Dict[str, str]:
    paths = {}
    for fig in figures:
        if fig.auto_generate:
            print(f"[MetaDataAgent] Figure auto-generation not implemented: {fig.id}")
            continue
        if fig.file_path:
            if base_path and not os.path.isabs(fig.file_path):
                resolved_path = os.path.join(base_path, fig.file_path)
            else:
                resolved_path = fig.file_path

            resolved_path = os.path.normpath(resolved_path)

            if os.path.exists(resolved_path):
                paths[fig.id] = resolved_path
            else:
                print(f"[MetaDataAgent] Warning: Figure file not found: {resolved_path}")
    return paths


def fix_latex_references(content: str) -> str:
    content = re.sub(r'\\%[-=]+\s*\n?', '', content)
    content = re.sub(r'^\s*\\%[-=]+.*$', '', content, flags=re.MULTILINE)
    content = re.sub(r'\n{3,}', '\n\n', content)
    content = re.sub(r'\\reftab\{([^}]+)\}', r'\\ref{tab:\1}', content)
    content = re.sub(r'\\reffig\{([^}]+)\}', r'\\ref{fig:\1}', content)
    content = re.sub(r'(Table~?\\ref\{)(?!tab:|fig:)([^}]+)\}', r'\1tab:\2}', content)
    content = re.sub(r'(Figure~?\\ref\{)(?!tab:|fig:)([^}]+)\}', r'\1fig:\2}', content)
    return content


def extract_valid_citation_keys(parsed_refs: List[Dict[str, Any]]) -> set:
    keys = set()
    for ref in parsed_refs:
        ref_id = ref.get("ref_id", "")
        if ref_id:
            keys.add(ref_id)
    return keys


def validate_and_fix_citations(
    content: str,
    valid_keys: set,
    remove_invalid: bool = True,
) -> Tuple[str, List[str], List[str]]:
    cite_pattern = r'\\(cite[pt]?|citeauthor|citeyear|citealt|citealp)\{([^}]+)\}'
    invalid_keys: List[str] = []
    valid_keys_used: List[str] = []

    def process_cite(match):
        cmd_name = match.group(1)
        cite_content = match.group(2)
        keys = [k.strip() for k in cite_content.split(',')]

        valid_in_cite = []
        for key in keys:
            if key in valid_keys:
                valid_in_cite.append(key)
                if key not in valid_keys_used:
                    valid_keys_used.append(key)
            else:
                if key not in invalid_keys:
                    invalid_keys.append(key)

        if remove_invalid:
            if valid_in_cite:
                return f'\\{cmd_name}{{{", ".join(valid_in_cite)}}}'
            return ''
        return match.group(0)

    fixed_content = re.sub(cite_pattern, process_cite, content)
    fixed_content = re.sub(r'\\(?:cite[pt]?|citeauthor|citeyear|citealt|citealp)\{\s*\}', '', fixed_content)
    fixed_content = re.sub(r'  +', ' ', fixed_content)
    fixed_content = re.sub(r' +([.,;:])', r'\1', fixed_content)
    return fixed_content, invalid_keys, valid_keys_used


def deduplicate_figure_environments(
    generated_sections: Dict[str, str],
    section_order: Optional[List[str]] = None,
) -> Dict[str, str]:
    if section_order:
        ordered_keys = [k for k in section_order if k in generated_sections]
        ordered_keys += [k for k in generated_sections if k not in ordered_keys]
    else:
        ordered_keys = list(generated_sections.keys())

    seen_labels: set = set()
    total_removed = 0

    for section_type in ordered_keys:
        content = generated_sections.get(section_type, "")
        if not content:
            continue

        env_pattern = re.compile(r'\\begin\{(figure\*?)\}.*?\\end\{\1\}', re.DOTALL)
        new_content = content
        offset = 0

        for m in env_pattern.finditer(content):
            block = m.group(0)
            labels = re.findall(r'\\label\{([^}]+)\}', block)
            label = labels[0] if labels else None
            if label and label in seen_labels:
                start = m.start() + offset
                end = m.end() + offset
                new_content = new_content[:start] + new_content[end:]
                offset += -(m.end() - m.start())
                total_removed += 1
            elif label:
                seen_labels.add(label)

        generated_sections[section_type] = new_content.strip()

    if total_removed > 0:
        print(f"[DeduplicateFigures] Removed {total_removed} duplicate figure environments")
    return generated_sections


def enforce_table_placement(
    sections: Dict[str, str],
    table_assignments: Dict[str, str],
) -> Dict[str, str]:
    if not table_assignments:
        return sections

    result = dict(sections)
    total_removed = 0

    for section_type, content in sections.items():
        if not content:
            continue

        env_pattern = re.compile(r'\\begin\{(table\*?)\}.*?\\end\{\1\}', re.DOTALL)
        new_content = content
        offset = 0

        for m in env_pattern.finditer(content):
            block = m.group(0)
            labels = re.findall(r'\\label\{([^}]+)\}', block)
            label = labels[0] if labels else None
            if label and label in table_assignments:
                assigned_section = table_assignments[label]
                if section_type != assigned_section:
                    start = m.start() + offset
                    end = m.end() + offset
                    new_content = new_content[:start] + new_content[end:]
                    offset -= (m.end() - m.start())
                    total_removed += 1

        result[section_type] = new_content.strip()

    if total_removed > 0:
        print(f"[EnforceTablePlacement] Removed {total_removed} misplaced table(s)")
    return result


def strip_code_path_references(
    generated_sections: Dict[str, str],
) -> Dict[str, str]:
    total_stripped = 0
    for section_type in list(generated_sections.keys()):
        content = generated_sections[section_type]
        original = content
        content = re.sub(
            r'(?:,?\s*(?:implemented|defined|derived|found|coded|written|specified|described)'
            r'\s+(?:in|from|within|via|using)\s+)?'
            r'\\texttt\{[^}]*(?:\.py|\.c|\.cc|\.cpp|\.R|\.jl|\.ipynb|code/)[^}]*\}',
            '',
            content,
            flags=re.IGNORECASE,
        )
        content = re.sub(
            r'\s*\((?:derived\s+from|from|in|see)\s+\\texttt\{[^}]*(?:\.py|\.c|\.cpp|code/)[^}]*\}\)',
            '',
            content,
            flags=re.IGNORECASE,
        )
        content = re.sub(r'\s*,\s*,', ',', content)
        content = re.sub(r'  +', ' ', content)

        if content != original:
            total_stripped += 1
            generated_sections[section_type] = content

    if total_stripped > 0:
        print(f"[StripCodePaths] Cleaned code path references in {total_stripped} section(s)")
    return generated_sections


def normalize_float_placement(content: str) -> str:
    if not content:
        return content
    content = re.sub(r'\\begin\{figure\*?\}\[t\]', lambda m: m.group(0).replace('[t]', '[htbp]'), content)
    content = re.sub(r'\\begin\{table\*?\}\[t\]', lambda m: m.group(0).replace('[t]', '[htbp]'), content)
    return content


def collect_typesetter_figure_ids(
    generated_sections: Dict[str, str],
    figures: Optional[List["FigureSpec"]],
    figure_paths: Optional[Dict[str, str]],
) -> List[str]:
    ids: set[str] = set()
    for fig in (figures or []):
        if getattr(fig, "id", None):
            ids.add(str(fig.id))
    for key in (figure_paths or {}).keys():
        if key:
            ids.add(str(key))

    pattern = r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}"
    for content in generated_sections.values():
        for raw in re.findall(pattern, content or ""):
            token = str(raw).strip()
            if not token:
                continue
            if "/" in token or token.startswith(".") or token.endswith((".png", ".jpg", ".jpeg", ".pdf", ".svg")):
                continue
            ids.add(token)
    return sorted(ids)


def generate_bib_file(references: List[Dict[str, Any]]) -> str:
    bib_entries = []
    for ref in references:
        if ref.get("bibtex"):
            bib_entries.append(ref["bibtex"])
        else:
            ref_id = ref.get("ref_id", "unknown")
            title = ref.get("title", "Unknown Title")
            authors = ref.get("authors", "Unknown Author")
            year = ref.get("year", 2024)
            entry = f"""@article{{{ref_id},
  title = {{{title}}},
  author = {{{authors}}},
  year = {{{year}}},
}}"""
            bib_entries.append(entry)
    return "\n\n".join(bib_entries)


def escape_latex(text: str) -> str:
    replacements = {
        '&': r'\&',
        '%': r'\%',
        '$': r'\$',
        '#': r'\#',
        '_': r'\_',
        '{': r'\{',
        '}': r'\}',
        '~': r'\textasciitilde{}',
        '^': r'\textasciicircum{}',
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def validate_main_tex_structure(main_tex_path: Path) -> List[str]:
    if not main_tex_path.exists():
        return [f"main.tex not found: {main_tex_path}"]
    try:
        text = main_tex_path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        return [f"cannot read main.tex: {e}"]

    errors: List[str] = []
    title_match = re.search(
        r'\\(?:icml)?title(?:\[[^\]]*\])?\{([^}]*)\}',
        text,
        flags=re.DOTALL,
    )
    if not title_match or not title_match.group(1).strip():
        errors.append("missing_or_empty_title")

    abstract_cmd = re.search(r'\\abstract\{([^}]*)\}', text, flags=re.DOTALL)
    abstract_env = re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', text, flags=re.DOTALL)
    abstract_text = abstract_cmd.group(1) if abstract_cmd else abstract_env.group(1) if abstract_env else ""
    if not abstract_text.strip():
        errors.append("missing_or_empty_abstract")

    return errors
