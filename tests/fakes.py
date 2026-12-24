"""HTTP stand-ins for GitHub, Gemini and Supabase Auth (integration tests only).

The GitHub fake stores real trees and commits, so publication is checked on content.
"""

import base64
import hashlib
import io
import json
import re
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

USERS = {"alice-token": "alice", "bob-token": "bob"}


class Fake:
    def __init__(self):
        self.files = {}
        self.objects, self.commits, self.refs, self.pulls = {}, {}, {}, {}
        self.turns, self.requests, self.log = [], [], []
        self.denied = {}  # (method, path fragment) -> status
        self.token = 201
        self.gate = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def handle_any(self):
                n = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(n)
                url = urlsplit(self.path)
                body = json.loads(raw) if raw else {}
                try:
                    status, out, kind = fake.route(
                        self.command,
                        unquote(url.path),
                        parse_qs(url.query),
                        body,
                        self.headers,
                    )
                except KeyError:
                    status, out, kind = 404, {"message": "Not Found"}, "json"
                data = out if isinstance(out, bytes) else json.dumps(out).encode()
                self.send_response(status)
                self.send_header(
                    "content-type",
                    {"json": "application/json", "sse": "text/event-stream"}.get(
                        kind, kind
                    ),
                )
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except BrokenPipeError:
                    pass

            do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    # --- repository model ---
    def commit(self, files, parents=()):
        tree = self.tree(files)
        sha = hashlib.sha1(
            repr((tree, parents, len(self.commits))).encode()
        ).hexdigest()
        self.commits[sha] = {"tree": tree, "parents": list(parents)}
        return sha

    def tree(self, files):
        sha = hashlib.sha1(json.dumps(files, sort_keys=True).encode()).hexdigest()
        self.objects[sha] = dict(files)
        return sha

    def at(self, ref):
        return self.objects[self.commits[self.refs.get(ref, ref)]["tree"]]

    def push(self, branch, **changes):
        files = dict(self.at(branch))
        files.update({k.replace("__", "."): v for k, v in changes.items()})
        self.refs[branch] = self.commit(files, (self.refs[branch],))

    def merge_on_github(self, n):
        p = self.pulls[n]
        files = self.at(p["head"])
        sha = self.commit(files, (self.refs[p["base"]],))
        self.refs[p["base"]] = sha
        p.update(state="closed", merged=True, merge_sha=sha)

    # --- routing ---
    def route(self, method, path, query, body, headers):
        self.log.append((method, path, body))
        if path == "/auth/v1/user":
            user = USERS.get(headers.get("authorization", "").removeprefix("Bearer "))
            return (200, {"id": user}, "json") if user else (401, {}, "json")
        if path.startswith("/models"):
            return self.gemini(path, body, headers)
        for (m, part), status in self.denied.items():
            if m == method and part in path:
                return (
                    status,
                    {"message": "Resource not accessible by integration"},
                    "json",
                )
        if path.startswith("/app/installations/"):
            if path.endswith("/access_tokens"):
                return self.token, {"token": "ghs_test"}, "json"
            return (
                200,
                {"permissions": dict.fromkeys(("contents", "pull_requests"), "write")},
                "json",
            )
        assert headers.get("authorization") == "Bearer ghs_test"
        if path == "/installation/repositories":
            return (
                200,
                {
                    "repositories": [
                        {"full_name": "org/project", "default_branch": "main"}
                    ]
                },
                "json",
            )
        assert path.startswith("/repos/org/project/"), path
        return (
            *self.github(method, path.removeprefix("/repos/org/project"), query, body),
            "json",
        )

    def github(self, method, path, query, body):
        if path.startswith("/tarball/"):
            files, buf = self.at(path[9:]), io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for name, text in files.items():
                    info = tarfile.TarInfo("org-project-abc/" + name)
                    info.size = len(text.encode())
                    info.mode = 0o755 if name.endswith(".sh") else 0o644
                    tar.addfile(info, io.BytesIO(text.encode()))
            return 200, buf.getvalue()
        if m := re.fullmatch(r"/git/(?:ref|refs)/heads/(.+)", path):
            branch = m[1]
            if method == "DELETE":
                del self.refs[branch]
                return 204, b""
            if method == "PATCH":
                if self.refs[branch] not in self.commits[body["sha"]]["parents"]:
                    return 422, {"message": "Update is not a fast forward"}
                assert body["force"] is False
                self.refs[branch] = body["sha"]
            return 200, {"object": {"sha": self.refs[branch]}}
        if path == "/git/refs":
            name = body["ref"].removeprefix("refs/heads/")
            assert name not in self.refs
            self.refs[name] = body["sha"]
            return 201, {}
        if path.startswith("/git/commits/"):
            return 200, {"tree": {"sha": self.commits[path[13:]]["tree"]}}
        if path == "/git/trees":
            files = dict(self.objects[body["base_tree"]])
            for e in body["tree"]:
                if e.get("content") is None:
                    files.pop(e["path"])
                else:
                    files[e["path"]] = e["content"]
            return 201, {"sha": self.tree(files)}
        if path == "/git/commits":
            sha = self.commit(self.objects[body["tree"]], tuple(body["parents"]))
            return 201, {"sha": sha}
        if path.startswith("/git/trees/"):
            return 200, {
                "tree": [{"path": p, "type": "blob"} for p in self.at(path[11:])]
            }
        if path.startswith("/compare/"):
            a, b = path[9:].split("...")
            a, b = self.at(a), self.at(b)
            return 200, {
                "files": [
                    {"filename": k} for k in a.keys() | b.keys() if a.get(k) != b.get(k)
                ]
            }
        if path.startswith("/contents/"):
            text = self.at(query["ref"][0])[path[10:]]
            return 200, {
                "type": "file",
                "encoding": "base64",
                "content": base64.b64encode(text.encode()).decode(),
            }
        if path == "/branches":
            return 200, [{"name": n} for n in self.refs]
        if path.startswith("/branches/"):
            return 200, {"protected": True}
        if path == "/pulls" and method == "GET":
            head = query["head"][0].split(":")[1]
            return 200, [
                self.pull(n)
                for n, p in self.pulls.items()
                if p["head"] == head and p["state"] == "open"
            ]
        if path == "/pulls":
            n = len(self.pulls) + 1
            self.pulls[n] = {**body, "state": "open", "merged": False}
            return 201, self.pull(n)
        if m := re.fullmatch(r"/pulls/(\d+)", path):
            if method == "PATCH":
                self.pulls[int(m[1])]["state"] = body["state"]
            return 200, self.pull(int(m[1]))
        if m := re.fullmatch(r"/pulls/(\d+)/merge", path):
            self.merge_on_github(int(m[1]))
            return 200, {"merged": True, "sha": self.pulls[int(m[1])]["merge_sha"]}
        if m := re.fullmatch(r"/commits/(\w+)", path):
            return 200, {"parents": [{"sha": p} for p in self.commits[m[1]]["parents"]]}
        if path.endswith("/check-runs"):
            return 200, {
                "check_runs": [
                    {"name": "ci", "status": "completed", "conclusion": "success"}
                ]
            }
        if path == "/deployments":
            return 200, []
        raise KeyError(path)

    def pull(self, n):
        p = self.pulls[n]
        head = self.refs.get(p["head"], "")
        return {
            "number": n, "html_url": f"https://github.com/org/project/pull/{n}", "state": p["state"],
            "merged": p["merged"], "merge_commit_sha": p.get("merge_sha"), "mergeable": True, "draft": False,
            "mergeable_state": "clean", "head": {"sha": head, "ref": p["head"]}, "base": {"ref": p["base"]},
        }  # fmt: skip

    # --- Gemini ---
    def gemini(self, path, body, headers):
        assert headers.get("x-goog-api-key") == "test-key"
        if path == "/models":
            names = [
                "gemini-3.1-flash-lite",
                "gemini-3.5-flash",
                "gemini-3.5-pro",
                "gemini-3.9-flash-preview",
            ]
            return (
                200,
                {
                    "models": [
                        {
                            "name": "models/" + n,
                            "supportedGenerationMethods": ["generateContent"],
                        }
                        for n in names
                    ]
                },
                "json",
            )
        self.requests.append((path.split("/")[2].split(":")[0], body))
        if self.gate:
            self.gate(len(self.requests))
        turn = self.turns.pop(0)
        if callable(turn):
            turn = turn(body)
        finish = "STOP"
        if isinstance(turn, dict):
            turn, finish = turn["parts"], turn["finish"]
        if isinstance(turn, tuple):
            status, error = turn
            return status, {"error": error}, "json"
        chunks = [
            {"candidates": [{"content": {"role": "model", "parts": [p]}}]}
            for p in (
                [{"text": turn[:5]}, {"text": turn[5:]}]
                if isinstance(turn, str)
                else turn
            )
        ]
        chunks[-1]["usageMetadata"] = {"totalTokenCount": 100}
        chunks[-1]["candidates"][0]["finishReason"] = finish
        return (
            200,
            "".join(f"data: {json.dumps(c)}\r\n\r\n" for c in chunks).encode(),
            "sse",
        )


def tool(name, **args):
    return {
        "functionCall": {"name": name, "args": args, "id": name + "-1"},
        "thoughtSignature": "c2ln",
    }


QUOTA_DAY = (429, {"status": "RESOURCE_EXHAUSTED", "details": [
    {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]})  # fmt: skip
QUOTA_MINUTE = (
    429,
    {"status": "RESOURCE_EXHAUSTED", "details": [{"retryDelay": "0s"}]},
)
