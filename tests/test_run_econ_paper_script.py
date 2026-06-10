"""Tests for the standalone economics paper runner."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.run_econ_paper import parse_args, run_econ_paper
from src.agents.metadata_agent.models import PaperGenerationResult


ROOT = Path(__file__).resolve().parents[1]


def _make_request(tmp_path: Path) -> Path:
    materials = tmp_path / "materials"
    (materials / "figures").mkdir(parents=True)
    (materials / "figures" / "main.pdf").write_bytes(b"%PDF-1.4\n")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": "econ-finance-artifact-manifest/v1",
                "materials_root": materials.as_posix(),
                "source_agent": "test",
                "figures": [
                    {
                        "id": "fig:main",
                        "path": "figures/main.pdf",
                        "section": "results",
                        "caption": "Main estimates.",
                        "semantic_role": "result_figure",
                        "target_type": "data_visualization",
                        "data_hash": "sha256:data",
                        "code_hash": "sha256:code",
                    }
                ],
                "tables": [],
            }
        ),
        encoding="utf-8",
    )
    request = tmp_path / "request.yaml"
    request.write_text(
        "\n".join(
            [
                'title: "Runner Test Paper"',
                'venue: "american-economic-review"',
                'idea_hypothesis: "Question."',
                'method: "Design."',
                'data: "Panel data."',
                'experiments: "Results."',
                'results: "Main results."',
                'robustness: "Checks."',
                "references: []",
                f'figures_manifest: "{manifest.as_posix()}"',
                "target_pages: 5",
                "compile_pdf: false",
            ]
        ),
        encoding="utf-8",
    )
    return request


def _read_events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_run_econ_paper_help_exits_zero():
    result = subprocess.run(
        [sys.executable, "scripts/run_econ_paper.py", "--help"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "--out" in result.stdout
    assert "--mock-llm" in result.stdout


@pytest.mark.asyncio
async def test_mock_llm_request_parse_writes_normalized_artifacts(tmp_path):
    request = _make_request(tmp_path)
    out = tmp_path / "out"
    args = parse_args(
        [
            str(request),
            "--out",
            str(out),
            "--mock-llm",
            "--no-pdf",
        ]
    )

    summary = await run_econ_paper(args, repo_root=ROOT)

    assert Path(summary["main_tex"]).is_file()
    assert (out / "events.jsonl").is_file()
    assert (out / "request.normalized.json").is_file()
    assert (out / "manifest.normalized.json").is_file()
    assert (out / "venue.normalized.json").is_file()
    assert (out / "config.redacted.yaml").is_file()
    assert "\\section{Introduction}" in Path(summary["main_tex"]).read_text(encoding="utf-8")
    normalized = json.loads((out / "manifest.normalized.json").read_text(encoding="utf-8"))
    assert normalized["figures"][0]["section"] == "results"


@pytest.mark.asyncio
async def test_mock_easypaper_client_generates_events_jsonl(tmp_path):
    request = _make_request(tmp_path)
    out = tmp_path / "out"
    args = parse_args(
        [
            str(request),
            "--out",
            str(out),
            "--model",
            "test-model",
            "--base-url",
            "http://127.0.0.1:9/v1",
            "--api-key",
            "test-key",
            "--no-pdf",
        ]
    )

    class FakeEasyPaper:
        def __init__(self, config):
            self.config = config

        async def generate(self, metadata, **kwargs):
            await kwargs["progress_callback"]({"type": "phase", "message": "fake"})
            main_tex = Path(kwargs["output_dir"]) / "main.tex"
            main_tex.write_text("\\documentclass{article}\n", encoding="utf-8")
            return PaperGenerationResult(
                status="ok",
                paper_title=metadata.title,
                output_path=kwargs["output_dir"],
                latex_content="\\documentclass{article}\n",
            )

    summary = await run_econ_paper(args, client_factory=FakeEasyPaper, repo_root=ROOT)

    assert Path(summary["main_tex"]).is_file()
    events = _read_events(out / "events.jsonl")
    assert [event["type"] for event in events] == [
        "runner_started",
        "phase",
        "runner_completed",
    ]
    redacted = (out / "config.redacted.yaml").read_text(encoding="utf-8")
    assert "test-key" not in redacted
    assert "***REDACTED***" in redacted
