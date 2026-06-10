# Baseline Test Report

Date: 2026-06-10

## Scope

This report records the fast-suite baseline after adding pytest markers and
isolating live LLM, local PDF, and LaTeX-dependent tests.

## Environment Notes

- Python: 3.12.3
- pytest: 9.0.3
- pytest-asyncio: 1.4.0
- Editable install command used: `python -m pip install -e .`
- Dev install attempted: `python -m pip install -e ".[dev]"`

The first editable install upgraded `botocore` to `1.43.26`, which conflicts
with the installed `aiobotocore 2.12.3` constraint. The dev install also upgraded
IPython to `9.14.1`, which conflicts with installed Spyder packages expecting
IPython `<9.0.0`. These are environment-level risks and were not introduced by
the test marker changes.

## Commands

```bash
python -m pip install -e .
python -c "import easypaper; print(easypaper.__file__)"
pytest tests/test_parse_agent.py -q
pytest tests/test_table_visual_preview.py -q
pytest tests/test_core_ref_analyzer.py tests/test_table_converter_enhanced.py::TestEndToEndPipeline -q
pytest tests/test_minimal_econ_finance_fixtures.py -q
pytest tests/test_econ_venue_configs.py -q
pytest tests/test_metadata_econ_fields.py -q
pytest tests/test_document_input_econ_constraints.py -q
pytest tests/test_plan_request_econ_fields.py -q
pytest tests/test_effective_venue_config.py -q
pytest tests/test_orchestrator_passes_econ_constraints.py -q
pytest tests/test_econ_section_taxonomy.py -q
pytest tests/test_required_section_normalization.py -q
pytest tests/test_planner_prompt_includes_econ_constraints.py tests/test_planner_format.py -q
pytest tests/test_planner_required_sections.py -q
pytest tests/test_econ_section_generation_content_brief.py -q
pytest tests/test_econ_body_section_sources.py -q
pytest tests/test_econ_section_prompt_style.py -q
pytest tests/test_execute_generation_passes_content_brief.py -q
pytest tests/test_assembly_order_econ.py -q
pytest tests/test_venue_abstract_limits.py tests/test_jfe_anonymous_output.py tests/test_qje_word_count_placeholder.py -q
pytest -m "not live_llm and not latex and not slow" -q
```

## Passing Checks

- Local import succeeds from `D:/myproject/EvoScientist/competitor_repos/easypaper-source/easypaper/__init__.py`.
- `tests/test_parse_agent.py`: `2 passed, 1 deselected`
- `tests/test_table_visual_preview.py`: `10 passed, 2 deselected`
- `tests/test_core_ref_analyzer.py tests/test_table_converter_enhanced.py::TestEndToEndPipeline`: `14 passed`
- `tests/test_minimal_econ_finance_fixtures.py`: `3 passed`
- `tests/test_econ_venue_configs.py`: `4 passed`
- `tests/test_metadata_econ_fields.py`: `3 passed`
- `tests/test_document_input_econ_constraints.py`: `5 passed`
- `tests/test_plan_request_econ_fields.py`: `4 passed`
- `tests/test_effective_venue_config.py`: `5 passed`
- `tests/test_orchestrator_passes_econ_constraints.py`: `2 passed`
- `tests/test_econ_section_taxonomy.py`: `5 passed`
- `tests/test_required_section_normalization.py`: `5 passed`
- `tests/test_planner_prompt_includes_econ_constraints.py tests/test_planner_format.py`: `14 passed`
- `tests/test_planner_required_sections.py`: `6 passed`
- `tests/test_econ_section_generation_content_brief.py`: `5 passed`
- `tests/test_econ_body_section_sources.py`: `4 passed`
- `tests/test_econ_section_prompt_style.py`: `5 passed`
- `tests/test_execute_generation_passes_content_brief.py`: `3 passed`
- `tests/test_assembly_order_econ.py`: `4 passed`
- `tests/test_venue_abstract_limits.py tests/test_jfe_anonymous_output.py tests/test_qje_word_count_placeholder.py`: `5 passed`
- Full fast suite now runs to completion without collection errors.

## Full Fast Suite Baseline

Command:

```bash
pytest -m "not live_llm and not latex and not slow" -q
```

Result:

```text
6 failed, 752 passed, 6 skipped, 4 deselected
```

The 4 deselected tests are marker-excluded live/LaTeX/slow tests.

## Remaining Baseline Failures

1. `tests/test_dag_migration.py::TestPromptLoader::test_load_existing_prompt`
   - Cause: `src/prompts/metadata/generation_system.txt` is missing, so
     `PromptLoader.load(...)` returns the fallback value.

2. `tests/test_narrative_section_shape_guards.py::test_planner_prompt_policy_requires_dedicated_conclusion`
   - Cause: `src/prompts/planner/step1_structure.txt` is missing.

3. `tests/test_plugin_config_template_sync.py::test_plugin_setup_skill_config_template_matches_example_config`
   - Cause: `configs/example.yaml` is missing.

4. `tests/test_plugin_config_template_sync.py::test_example_config_matches_current_schema_shape`
   - Cause: `configs/example.yaml` is missing.

5. `tests/test_plugin_config_template_sync.py::test_setup_skill_mentions_synchronized_config_template`
   - Cause: `plugins/easypaper/skills/easypaper-setup-environment/SKILL.md`
     is missing.

6. `tests/test_skills_bootstrap.py::test_builtin_packaged_tree_matches_canonical_skills_tree`
   - Cause: the canonical `skills/` tree is missing while packaged builtin
     skills exist under `src/skills/builtin/`.

## P0.2 Changes Applied

- Added pytest markers for `unit`, `mock`, `integration`, `live_llm`, `latex`,
  and `slow`.
- Set default pytest fast-suite marker expression to exclude live LLM, LaTeX,
  and slow tests.
- Removed a hardcoded OpenRouter API key from `tests/test_parse_agent.py`.
- Replaced the hardcoded local PDF path with `EASYPAPER_PARSE_TEST_PDF`.
- Marked live ParseAgent PDF parsing as `live_llm` and `slow`.
- Marked real pdflatex preview tests as `latex`.
- Added lightweight test import helpers and shared core-reference fixtures so
  the fast suite can collect and run.
- Updated Python 3.12/pytest 9-sensitive table converter tests to use
  `asyncio.run(...)`.

## P0.2 Acceptance

- Fast suite does not require a real API key.
- Fast suite does not depend on a hardcoded local PDF path.
- Fast suite excludes tests that require pdflatex.
- Remaining failures are recorded and attributable to missing repository assets,
  not to live LLM, LaTeX, or local PDF access.
