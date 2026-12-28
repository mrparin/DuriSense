from pathlib import Path

import pytest

VERSIONS = sorted((Path(__file__).parents[1] / "migrations" / "versions").glob("*.py"))


@pytest.mark.parametrize("path", VERSIONS, ids=lambda path: path.stem)
def test_revision_does_not_depend_on_the_current_models(path):
    """Tables taken from today's models already contain later columns, and an empty database cannot be set up."""
    assert "from app" not in path.read_text(encoding="utf-8")
