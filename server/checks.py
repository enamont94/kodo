"""Demo mode only: file rules and checks for the local Git repository."""

import re
from pathlib import Path

from . import scm, store
from .gateway import SECRET, clean


def safe(path):
    return bool(
        re.fullmatch(r"[\w/-][\w./-]{0,199}", path)
        and not path.startswith("/")
        and not re.search(
            r"(?i)(?:^|/)\.|(?:^|[./_-])(?:tests?|spec|fixtures?|conftest|e2e|cypress|playwright|jest|vitest|__mocks__|mocks?|snapshots?|migrations?|vendor|node_modules|coverage|dist|build|__tests__)(?:[./_-]|$)|(?:secret|credentials?|lockfile|password|\.lock|dockerfile|package(?:-lock)?\.json|config\.|\.pem|\.key|\.env)",
            path,
        )
        and Path(path).suffix
        in {
            ".js",
            ".jsx",
            ".tsx",
            ".ts",
            ".py",
            ".go",
            ".rs",
            ".java",
            ".html",
            ".css",
            ".md",
            ".vue",
            ".svelte",
            ".scss",
            ".json",
        }
    )


def target(p, path):
    if not safe(path):
        raise ValueError("Chemin protégé")
    f = p / path
    if f.resolve() != f or f.is_symlink():
        raise ValueError("Lien interdit")
    return f


def files(p, prompt):
    words = set(re.findall(r"\w{3,}", prompt.lower()))
    result = {}
    for path in git_paths(p):
        if not safe(path):
            continue
        f = p / path
        if not f.is_file() or f.is_symlink() or f.stat().st_size > 50000:
            continue
        body = f.read_text(errors="replace")
        if SECRET.search(body) or "\0" in body:
            continue
        result[path] = body
        if len(result) >= 500:
            break

    def score(k):
        return sum(5 * (w in k.lower()) + (w in result[k].lower()) for w in words)

    return {k: result[k] for k in sorted(result, key=score, reverse=True)}


def git_paths(p):
    return scm.git(p, "ls-files", "-z").split("\0")[:-1]


def patch(p, edits):
    if not 1 <= len(edits) <= 20:
        raise ValueError("Nombre de modifications invalide")
    pending = {}
    for edit in edits:
        path = edit["path"]
        f = target(p, path)
        old, new = edit["old"], clean(edit["new"])
        s = pending.get(path)
        if s is None:
            s = clean(f.read_text()) if f.exists() else ""
        if (not old and (f.exists() or s)) or (old and s.count(old) != 1):
            raise ValueError("Ancre non unique dans " + path)
        pending[path] = clean(s.replace(old, new, 1))
    for path, s in pending.items():
        f = target(p, path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(s)
        scm.git(p, "add", "--", path)


def review(p, j):
    paths = scm.git(p, "diff", "--cached", "--name-only", "-z").split("\0")[:-1]
    if not paths or len(paths) > 20:
        raise ValueError("Diff vide ou trop large")
    for path in paths:
        f = target(p, path)
        if f.exists():
            clean(f.read_text())
    diff = clean(scm.git(p, "diff", "--cached", "--no-ext-diff"))
    if len(diff) > 80000:
        raise ValueError("Diff trop volumineux")
    j.update(diff=diff, tree=scm.git(p, "write-tree").strip())
    scm.git(p, "diff", "--cached", "--check")


def checks(j, p):
    s = (p / "index.html").read_text()
    if not re.search(r"<h1>[^<>]+</h1>", s) or not s.endswith("</html>\n"):
        raise ValueError("Structure HTML invalide")
    store.event(j["id"], "QA · structure HTML validée")
