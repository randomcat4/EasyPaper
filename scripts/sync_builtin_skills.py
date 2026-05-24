"""Sync packaged built-in skills from the canonical repository skill tree."""

from __future__ import annotations

import shutil
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_SKILLS = REPO_ROOT / "skills"
PACKAGED_SKILLS = REPO_ROOT / "src" / "skills" / "builtin"


def sync_builtin_skills() -> None:
    """Refresh ``src/skills/builtin`` from canonical ``skills`` YAML files."""
    PACKAGED_SKILLS.mkdir(parents=True, exist_ok=True)
    for child in PACKAGED_SKILLS.iterdir():
        if child.name == "__init__.py" or child.name == "__pycache__":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()

    for source in sorted(CANONICAL_SKILLS.rglob("*.yaml")):
        relative = source.relative_to(CANONICAL_SKILLS)
        target = PACKAGED_SKILLS / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


if __name__ == "__main__":
    sync_builtin_skills()
