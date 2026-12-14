import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from server import checks, scm, store, worker


def test_services(tmp_path, monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("Set TEST_DATABASE_URL and TEST_REDIS_URL")
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("REDIS_URL", os.environ["TEST_REDIS_URL"])
    monkeypatch.setenv("KODO_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(
        "PROJECTS",
        json.dumps(
            {
                "org/project": {
                    "users": ["alice"],
                    "branches": ["main"],
                    "local": True,
                    "acceptance_review": False,
                }
            }
        ),
    )
    monkeypatch.setenv(
        "MODELS", json.dumps({"local": {"id": "gpt-4o-mini", "local": True}})
    )
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            old, new = ("Bonjour", "Alpha") if len(requests) == 1 else ("Alpha", "Beta")
            result = dict(
                plan="Update title", edits=[dict(path="index.html", old=old, new=new)]
            )
            data = json.dumps(
                dict(
                    id="chatcmpl-demo",
                    model="gpt-4o-mini",
                    created=1,
                    object="chat.completion",
                    choices=[
                        dict(
                            index=0,
                            finish_reason="stop",
                            message=dict(role="assistant", content=json.dumps(result)),
                        )
                    ],
                    usage=dict(prompt_tokens=30, completion_tokens=20, total_tokens=50),
                )
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{server.server_port}/v1")
    store.init()

    def clone(j, cfg, p):
        scm.git(p.parent, "clone", scm.seed(), str(p))
        (p / ".env").write_text("PRIVATE_VALUE")
        j["base"] = scm.git(p, "rev-parse", "HEAD").strip()

    def qa(j, cfg, p, guard):
        if "Beta" not in (p / "index.html").read_text():
            raise ValueError("Expected Beta")

    monkeypatch.setattr(scm, "clone", clone)
    monkeypatch.setattr(checks, "checks", qa)
    i = store.create(
        "alice",
        dict(repo="org/project", branch="main", prompt="Update heading", model="local"),
    )
    assert store.next_job() == i
    worker.run(i)
    print(store.events(i))
    assert store.get(i)["state"] == "review"
    assert (
        len(requests) == 2
        and "Expected Beta" in str(requests[1])
        and "PRIVATE_VALUE" not in str(requests)
    )
    server.shutdown()
    server.server_close()
