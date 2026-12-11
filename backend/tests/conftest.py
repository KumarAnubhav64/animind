import os
import sys
from pathlib import Path

# Tests exercise the Groq request-budget logic; a local .env may select another provider.
os.environ["ANIMIND_LLM_PROVIDER"] = "groq"


sys.path.insert(0, str(Path(__file__).parent.parent))


import pytest


@pytest.fixture
def isolated_storage(tmp_path, monkeypatch):
    """Throwaway DB + media dir; never touches backend/animind.db or backend/media."""
    from app.config import get_settings
    from app.db import session as db_session

    monkeypatch.setenv("ANIMIND_DATABASE_URL", str(tmp_path / "test.db"))
    monkeypatch.setenv("ANIMIND_MEDIA_DIR", str(tmp_path / "media"))
    (tmp_path / "media").mkdir()
    get_settings.cache_clear()
    db_session.reset_engine()
    yield tmp_path
    db_session.reset_engine()
    get_settings.cache_clear()
