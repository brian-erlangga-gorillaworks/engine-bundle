"""Seed the ticket task's feature branch with a short PRD."""
from pathlib import Path

prd = Path("docs/prd/tags.md")
prd.parent.mkdir(parents=True, exist_ok=True)
prd.write_text("""# PRD: tags

Problem: notes pile up.
User flows: 1. add a tag to a note 2. filter the list by tag.
Golden inputs: scenario: add three notes, tag two, filter.
Acceptance: filtering by a tag shows only its notes.
""", encoding="utf-8")
