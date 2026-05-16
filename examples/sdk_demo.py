#!/usr/bin/env python3
"""
Minimal EasyPaper SDK example.

This script reads one metadata JSON file and generates a paper with the
in-process Python SDK. It does not require the FastAPI server.

Usage:
    uv run python examples/sdk_demo.py --metadata examples/template/meta.json

    uv run python examples/sdk_demo.py \
        --metadata metadata.json \
        --config configs/openrouter.yaml \
        --output-dir outputs/my_paper \
        --no-pdf
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from easypaper import EasyPaper, PaperGenerationRequest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate one paper from a metadata.json file using EasyPaper SDK."
    )
    parser.add_argument(
        "--metadata",
        default="metadata.json",
        help=(
            "Path to metadata JSON. The JSON should contain title, "
            "idea_hypothesis, method, data, experiments, and optional references, "
            "figures, tables, template_path, style_guide, target_pages, etc."
        ),
    )
    parser.add_argument(
        "--config",
        default="configs/openrouter.yaml",
        help=(
            "Path to EasyPaper agent/model config YAML. Use a config with valid "
            "model API keys, or set AGENT_CONFIG_PATH and omit this argument."
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Where generated LaTeX/PDF artifacts are saved. If omitted, uses "
            "output_dir from metadata JSON, or the EasyPaper default."
        ),
    )
    parser.add_argument(
        "--no-pdf",
        action="store_true",
        help=(
            "Generate LaTeX only. Use this when you do not have a LaTeX toolchain "
            "or do not need a compiled PDF."
        ),
    )
    parser.add_argument(
        "--no-review",
        action="store_true",
        help="Disable the review/revision loop for faster but less polished output.",
    )
    parser.add_argument(
        "--max-review-iterations",
        type=int,
        default=None,
        help=(
            "Maximum review iterations. If omitted, uses metadata JSON value or "
            "the SDK default."
        ),
    )
    parser.add_argument(
        "--no-planning",
        action="store_true",
        help="Disable the planning phase. Normally keep planning enabled.",
    )
    return parser


def load_request(metadata_path: Path, args: argparse.Namespace) -> PaperGenerationRequest:
    """
    Load metadata JSON and apply command-line overrides.

    Important JSON fields:
    - title, idea_hypothesis, method, data, experiments: required paper content brief.
    - references: optional list of BibTeX entries or citation strings.
    - template_path: optional .zip LaTeX template. Required for high-quality PDF output.
    - figures/tables: optional asset specs with file_path/caption/description.
    - target_pages: optional target length, e.g. 8 for many conference papers.
    - output_dir: optional output folder; can be overridden by --output-dir.
    - compile_pdf, enable_review, enable_planning: optional runtime flags.
    """
    raw: dict[str, Any] = json.loads(metadata_path.read_text(encoding="utf-8"))

    # Command-line overrides win over values inside metadata.json.
    if args.output_dir:
        raw["output_dir"] = args.output_dir
    if args.no_pdf:
        raw["compile_pdf"] = False
    if args.no_review:
        raw["enable_review"] = False
    if args.max_review_iterations is not None:
        raw["max_review_iterations"] = args.max_review_iterations
    if args.no_planning:
        raw["enable_planning"] = False

    return PaperGenerationRequest.model_validate(raw)


def generate_options(request: PaperGenerationRequest) -> dict[str, Any]:
    """
    Extract runtime options accepted by EasyPaper.generate().

    PaperGenerationRequest contains both paper metadata and generation controls.
    EasyPaper.generate() expects the metadata object as the first argument and
    these runtime controls as keyword arguments.
    """
    return {
        "output_dir": request.output_dir,
        "save_output": request.save_output,
        "compile_pdf": request.compile_pdf,
        "figures_source_dir": request.figures_source_dir,
        "target_pages": request.target_pages,
        "enable_review": request.enable_review,
        "max_review_iterations": request.max_review_iterations,
        "enable_planning": request.enable_planning,
        "enable_exemplar": request.enable_exemplar,
        "enable_vlm_review": request.enable_vlm_review,
        "enable_user_feedback": request.enable_user_feedback,
        "artifacts_prefix": request.artifacts_prefix or "",
    }


async def main() -> None:
    args = build_parser().parse_args()
    metadata_path = Path(args.metadata).expanduser().resolve()
    config_path = Path(args.config).expanduser()

    request = load_request(metadata_path, args)
    metadata = request.to_metadata()
    options = generate_options(request)

    ep = EasyPaper(config_path=str(config_path))
    result = await ep.generate(metadata, **options)

    print(f"Status: {result.status}")
    print(f"Title: {result.paper_title}")
    print(f"Word count: {result.total_word_count}")
    print(f"Output path: {result.output_path}")
    print(f"PDF path: {result.pdf_path}")
    if result.errors:
        print("Errors:")
        for error in result.errors:
            print(f"- {error}")


if __name__ == "__main__":
    asyncio.run(main())
