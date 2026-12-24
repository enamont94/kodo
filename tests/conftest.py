import json
import os

import pytest

from server import gateway, scm, store
from tests.fakes import Fake

CALC = "def add(a, b):\n    return a - b\n"
TEST = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
FILES = {
    "README.md": "# Projet\n",
    "calc.py": CALC,
    "tests/test_calc.py": TEST,
    "conftest.py": "",
    "run.sh": "echo ok\n",
    ".env": "API_KEY=never-leaves\n",
    "settings.py": 'PASSWORD = "hunter2hunter2"\nDEBUG = True\n',
}


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Real PostgreSQL and Redis, simulated GitHub, Gemini and Supabase Auth."""
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("Set TEST_DATABASE_URL and TEST_REDIS_URL")
    f = Fake()
    f.refs["main"] = f.commit(FILES)
    for k in (
        "KODO_DEMO",
        "KODO_RUNNER",
        "KODO_ALLOW_ACTIONS",
        "VERCEL_ENV",
        "GEMINI_MODEL",
    ):
        monkeypatch.delenv(k, raising=False)
    env = {
        "DATABASE_URL": os.environ["TEST_DATABASE_URL"],
        "REDIS_URL": os.environ["TEST_REDIS_URL"],
        "KODO_HOME": str(tmp_path / "home"),
        "GITHUB_API": f.url,
        "GEMINI_BASE": f.url,
        "GEMINI_API_KEY": "test-key",
        "SUPABASE_URL": f.url,
        "SUPABASE_ANON_KEY": "anon",
        "GITHUB_APP_ID": "1",
        "GITHUB_PRIVATE_KEY": "x",
        "PROJECTS": json.dumps({"*": {"users": ["alice"], "installation": 7}}),
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(scm, "_app_jwt", lambda: "jwt")
    for cache in (scm._tokens, scm._found, scm._granted, scm._trees, gateway._catalog):
        cache.clear()
    store.queue().flushdb()
    while store._idle:
        store._idle.pop()[0].close()
    with store.db() as sql:
        sql("DROP SCHEMA IF EXISTS kodo CASCADE")
    store.init()
    store.save_setting("alice", "share/org/project", True)
    yield f
    f.server.shutdown()
