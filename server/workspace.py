"""A repository at one commit plus the mission's uncommitted changes.

Files come from the GitHub tarball: no git binary, credential or .git directory
is ever present next to the code. Nothing here executes repository content.
"""

import difflib
import fnmatch
import re
import shutil
import tarfile
from pathlib import Path, PurePosixPath

from . import gateway

MAX_BYTES = 300_000_000
MAX_FILES = 30_000
SKIP = re.compile(
    r"(?:^|/)(?:node_modules|\.git|\.next|dist|build|vendor|__pycache__|\.venv)(?:/|$)"
)
PRIVATE = re.compile(
    r"(?i)(?:^|/)(?:\.env(?!\.(?:example|sample|template)$)[^/]*|\.npmrc|\.netrc|\.pypirc|id_(?:rsa|ed25519|ecdsa)[^/]*"
    r"|[^/]*\.(?:pem|key|p12|pfx|jks|keystore)|\.aws/.*|\.ssh/.*|service[-_]?account[^/]*\.json)$"
)
MAIN = re.compile(
    r"(?i)^(?:[^/]+/)?(?:readme(?:\.md)?|package\.json|pyproject\.toml|requirements\.txt|(?:docker-)?compose\.ya?ml|go\.mod|cargo\.toml|agents\.md|claude\.md)$"
)
LOCKED = re.compile(r"(?i)^(?:\.git|\.github/(?:workflows|actions))(?:/|$)")


def check(path, write=False):
    """Normalise a repository path or refuse it."""
    path = str(path).strip().removeprefix("./")
    p = PurePosixPath(path)
    if (
        not path
        or len(path) > 300
        or p.is_absolute()
        or ".." in p.parts
        or "\\" in path
        or re.search(r"[\x00-\x1f\x7f]", path)
        or any(len(x.encode()) > 200 for x in p.parts)
        or ".git" in (x.lower() for x in p.parts)
    ):
        raise ValueError("Chemin refusé : " + path[:120])
    path = str(p)
    if PRIVATE.search(path):
        raise ValueError("Fichier privé, jamais lu ni modifié : " + path)
    if write and LOCKED.search(path):
        raise ValueError(
            "Fichier CI protégé. L’utilisateur doit le modifier lui-même : " + path
        )
    return path


def lines(text):
    """Lines with their ending, split on \\n only, as Git does."""
    return re.findall(r"[^\n]*\n|[^\n]+", text or "")


class Workspace:
    def __init__(self, root, base):
        self.root = Path(root).resolve()
        self.base = base
        self.changes = {}  # path -> new text, or None when deleted
        self.originals = {}  # path -> text at base, or None when new
        self.links = set()

    @classmethod
    def unpack(cls, archive, root, base):
        root = Path(root)
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        total, count, links = 0, 0, set()
        with tarfile.open(archive, "r:gz") as tar:
            for m in tar:
                # Links and devices are dropped: they could escape the workspace.
                rel = m.name.split("/", 1)[1] if "/" in m.name else ""
                if not m.isfile() or not rel:
                    if m.issym() or m.islnk():
                        links.add(rel)
                    continue
                if ".." in PurePosixPath(rel).parts or rel.startswith("/"):
                    raise ValueError("Archive refusée")
                total += m.size
                count += 1
                if total > MAX_BYTES or count > MAX_FILES:
                    raise ValueError("Dépôt trop volumineux pour Kodo")
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                target.chmod(0o755 if m.mode & 0o111 else 0o644)
        ws = cls(root, base)
        ws.links = links
        return ws

    def restore(self, changes):
        for path, body in changes.items():
            self._set(path, body)

    def paths(self):
        out = []
        for f in self.root.rglob("*"):
            rel = f.relative_to(self.root).as_posix()
            if f.is_file() and not SKIP.search(rel):
                out.append(rel)
        return sorted(out)

    def _text(self, path):
        f = self.root / path
        if not f.is_file():
            return None
        if f.stat().st_size > 1_000_000:
            raise ValueError("Fichier trop volumineux : " + path)
        try:
            body = f.read_bytes().decode()
        except UnicodeDecodeError:
            raise ValueError("Fichier binaire : " + path) from None
        if "\0" in body:
            raise ValueError("Fichier binaire : " + path)
        return body

    def _set(self, path, body):
        path = check(path, write=True)
        if path in self.links:
            raise ValueError("Lien symbolique, non modifiable : " + path)
        if path not in self.originals:
            self.originals[path] = self._text(path)
        f = self.root / path
        if body is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(body.encode())
        if body == self.originals[path]:
            self.changes.pop(path, None)
        else:
            self.changes[path] = body

    # --- operations offered to the agent ---

    def list(self, pattern="", limit=400):
        paths = self.paths()
        if pattern:
            paths = [
                p
                for p in paths
                if fnmatch.fnmatch(p, pattern)
                or p.startswith(pattern.rstrip("/") + "/")
            ]
        more = len(paths) - limit
        return (
            "\n".join(paths[:limit])
            + (f"\n… {more} autres fichiers, précisez le motif" if more > 0 else "")
            or "Aucun fichier"
        )

    def overview(self, budget=24000):
        """Paths and main files, given with the request to save exploration turns."""
        paths = self.paths()
        out = ["Files:\n" + self.list(limit=250)]
        for path in sorted((p for p in paths if MAIN.search(p)), key=lambda p: (p.count("/"), p))[:10]:  # fmt: skip
            try:
                body = self.read(path, 1, 120)[:4000]
            except ValueError:
                continue
            budget -= len(body)
            if budget < 0:
                break
            out.append(f"--- {path} (beginning)\n{body}")
        return "\n\n".join(out)

    def read(self, path, start=1, end=None):
        path = check(path)
        body = self._text(path)
        if body is None:
            raise ValueError("Fichier introuvable : " + path)
        rows = gateway.redact(body).split("\n")
        rows = rows[:-1] if rows[-1] == "" else rows
        start = max(1, int(start or 1))
        end = min(len(rows), int(end or start + 399), start + 599)
        out, size = [], 0
        for n in range(start, end + 1):
            row = f"{n}\t{rows[n - 1][:1000]}"
            size += len(row) + 1
            if size > 32000:
                end = n - 1
                break
            out.append(row)
        tail = f"\n[{len(rows)} lignes, affichées {start}-{end}]"
        return "\n".join(out) + tail

    def search(self, query, pattern="", limit=80):
        # Literal, case-insensitive: a model-supplied regex could hang the worker.
        needle = str(query).lower()
        if len(needle) < 2:
            raise ValueError("Recherche trop courte")
        hits = []
        for path in self.paths():
            if PRIVATE.search(path) or (
                pattern
                and not fnmatch.fnmatch(path, pattern)
                and not path.startswith(pattern.rstrip("/") + "/")
            ):
                continue
            try:
                body = self._text(path)
            except ValueError:
                continue
            if body is None or needle not in body.lower():
                continue
            # Mask the whole file first: one line of a key is not recognisable alone.
            for n, line in enumerate(gateway.redact(body).split("\n"), 1):
                if needle in line.lower():
                    hits.append(f"{path}:{n}: {line.strip()[:220]}")
                    if len(hits) >= limit:
                        return "\n".join(hits) + "\n… limite atteinte, précisez"
        return "\n".join(hits) or "Aucun résultat"

    def edit(self, path, old, new):
        path = check(path, write=True)
        body = self._text(path)
        if body is None:
            raise ValueError("Fichier introuvable : " + path)
        if gateway.MASK in old + new or gateway.KEPT in new:
            raise ValueError("Un passage masqué ne peut pas être modifié")
        crlf = "\r\n" in body
        if crlf:
            old, new = (
                s.replace("\r\n", "\n").replace("\n", "\r\n") for s in (old, new)
            )
        n = body.count(old) if old else 0
        if n != 1:
            raise ValueError(
                f"Le texte à remplacer apparaît {n} fois dans {path} ; il doit être exact et unique"
            )
        self._set(path, gateway_checked(new, body.replace(old, new, 1), body))
        return "Modifié : " + path

    def write(self, path, content):
        path = check(path, write=True)
        if gateway.MASK in content:
            raise ValueError("Contenu masqué : utilisez une modification ciblée")
        if len(content) > 400_000:
            raise ValueError("Fichier trop volumineux")
        before = self._text(path)  # refuses to replace a binary file
        existed = before is not None
        self._set(path, gateway_checked(content, content, before))
        return ("Remplacé : " if existed else "Créé : ") + path

    def delete(self, path):
        path = check(path, write=True)
        if self._text(path) is None:
            raise ValueError("Fichier introuvable : " + path)
        self._set(path, None)
        return "Supprimé : " + path

    # --- result ---

    def diff(self):
        """What will be published. Existing credentials are masked; additions never are."""
        out, files = [], []
        for path in sorted(self.changes):
            before, after = self.originals[path], self.changes[path]
            rows = list(
                difflib.unified_diff(
                    lines(before),
                    lines(after),
                    "/dev/null" if before is None else "a/" + path,
                    "/dev/null" if after is None else "b/" + path,
                )
            )
            out.append(f"diff --git a/{path} b/{path}\n")
            if before is None or after is None:
                mode = "100755" if self.executable(path) else "100644"
                out.append(
                    ("new" if before is None else "deleted") + f" file mode {mode}\n"
                )
            rows = [*rows[:2], *masked(rows[2:], before)]
            out += [
                r if r.endswith("\n") else r + "\n\\ No newline at end of file\n"
                for r in rows
            ]
            files.append(
                {
                    "path": path,
                    "status": "added"
                    if before is None
                    else "deleted"
                    if after is None
                    else "modified",
                    "additions": sum(r[0] == "+" for r in rows[2:]),
                    "deletions": sum(r[0] == "-" for r in rows[2:]),
                }
            )
        return "".join(out), files

    def executable(self, path):
        f = self.root / path
        return f.is_file() and bool(f.stat().st_mode & 0o111)


def patch(path, before, after, limit=120):
    """One edit, as shown in the conversation. The full diff is what gets approved."""
    rows = list(difflib.unified_diff(lines(before), lines(after), n=2))[2:]
    shown = [r.rstrip("\n") for r in masked(rows[:limit], before)]
    head = [
        "--- " + ("/dev/null" if before is None else "a/" + path),
        "+++ " + ("/dev/null" if after is None else "b/" + path),
    ]
    return {
        "patch": "\n".join(r[:500] for r in head + shown),
        "additions": sum(r[0] == "+" for r in rows),
        "deletions": sum(r[0] == "-" for r in rows),
    }


def masked(rows, before):
    """Hide the credentials the file already held. An addition is otherwise untouched:
    a new value is always shown to the person who approves."""
    safe, n = lines(gateway.redact(before or "")), 0
    existing = gateway.secrets(before)
    for r in rows:
        if r.startswith("@@"):
            n = int(re.match(r"@@ -(\d+)", r)[1]) - 1
            if re.match(r"@@ -\d+,0 ", r):
                n += 1
        elif r[0] in " -":
            r = r[0] + (safe[n] if n < len(safe) else gateway.MASK + "\n")
            n += 1
        elif r[0] == "+":
            for value in existing:
                r = r.replace(value, gateway.KEPT)
        yield r


def gateway_checked(written, whole, before):
    """Refuse a credential introduced by the agent, not one already in the file."""
    gateway.clean(written, before)
    return whole
