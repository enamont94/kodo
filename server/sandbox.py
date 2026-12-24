"""One disposable, unprivileged, offline container per mission (worker only)."""

import io
import json
import os
import re
import selectors
import shutil
import subprocess
import tarfile
import tempfile
import time
import tomllib
from pathlib import PurePosixPath

from . import gateway, workspace

IMAGE = "kodo-runner:local"


def available():
    if not shutil.which("docker"):
        return False
    try:
        return (
            subprocess.run(
                ["docker", "info"], capture_output=True, timeout=10
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def run_args(name, image, network, job=""):
    return [
        "docker", "run", "-d", "--rm", "--init", "--pull=never",
        "--name", name,
        "--label", "kodo=1",
        "--label", "kodo-job=" + job,
        "--network", network,
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=512",
        "--cpus=2",
        "--memory=3g",
        "--memory-swap=3g",
        "--user=" + INSTALLER,
        "--tmpfs", "/work:rw,exec,size=2g,mode=1777",
        "--tmpfs", "/tmp:rw,exec,size=512m,mode=1777",
        "-e", "HOME=/tmp",
        "-e", "CI=1",
        "-e", "PYTHONPATH=/work/src",
        "-e", "PIP_DISABLE_PIP_VERSION_CHECK=1",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PATH=/work/.kodo-venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "-w", "/work",
        "--entrypoint", "sleep",
        image, "3600",
    ]  # fmt: skip


REGISTRY = "https://registry.npmjs.org/"
DIRS = ("", "web/", "frontend/", "app/")
REQUIREMENTS = ("requirements.txt", "requirements-dev.txt")
PYPROJECT = "kodo-pyproject.txt"
# name[extra] ==1.2 ; marker   No path, URL, VCS reference or pip option.
PACKAGE = re.compile(
    r"[A-Za-z0-9][\w.-]*(?:\[[\w,. -]+\])?\s*(?:[<>=!~][\w.*+!<>=~, -]*)?(?:;[^@/\\]*)?"
)
# A version range, a tag, a local folder or an alias of a registry package.
NPM_SPEC = re.compile(
    r"(?:npm:(?:@[\w.-]+/)?[\w.-]+(?:@|$))?[\w.^~<>=|*+ \t-]*|(?:file|link):[\w./@-]*|\$[\w./@-]+"
)
CHECKS = re.compile(
    r"(?i)(?:^|/)(?:tests?|__tests__|e2e|spec)/|(?:^|/)(?:test_[^/]*|conftest)\.py$|_test\.\w+$|\.(?:test|spec)\.\w+$"
    r"|(?:^|/)(?:pytest\.ini|tox\.ini|setup\.cfg|(?:jest|vitest|playwright)\.config\.\w+)$"
)
INSTALLER, AGENT = "65533:65533", "65534:65534"
DEPS = r"-user 65533 \( -name node_modules -o -name .kodo-venv \) -prune"
# Run by both users in turn: each erases what it owns, except installed dependencies
# and the directories that hold them. A link the agent made to a file of the installer
# belongs to the installer, hence the second pass.
CLEAN = f"""
find /work -mindepth 1 {DEPS} -o -user $(id -u) ! \\( -user 65533 -type d \\) -prune -exec chmod -R u+rwX {{}} + 2>/dev/null
find /work -mindepth 1 {DEPS} -o -user $(id -u) ! \\( -user 65533 -type d \\) -prune -print0 | xargs -0 -r rm -rf --
chmod -R u+rwX /tmp/* /tmp/.[!.]* /dev/shm/* 2>/dev/null
find /tmp /dev/shm -mindepth 1 -maxdepth 1 -user $(id -u) -print0 | xargs -0 -r rm -rf --
"""
LEFT = f"""
test -z "$(find /tmp /dev/shm -mindepth 1 -print -quit; find /work -mindepth 1 {DEPS} -o ! \\( -user 65533 -type d \\) -print -quit)"
"""
# The base commit declares dependencies in a form Kodo cannot install.
NO_LOCK = (
    "Dépendances npm sans package-lock.json (pnpm et yarn ne sont pas pris en charge)"
)


def _scripts(body):
    try:
        return json.loads(body or "{}").get("scripts", {})
    except (ValueError, AttributeError):
        return None


class Sandbox:
    """Dependencies are installed online by a separate user, from the base commit's
    manifests only: neither the source nor an edit of the agent is present while the
    network is up. The network is then cut, and only then does the code arrive."""

    def __init__(self, job, ws, cfg, guard, emit, owner=""):
        self.job = re.sub(r"[^a-z0-9]", "", job["id"])[:32]
        self.name = "kodo-" + self.job + ("-" + owner[:8] if owner else "")
        self.ws, self.guard, self.emit = ws, guard, emit
        self.image = cfg.get("runner_image") or os.getenv("KODO_IMAGE", IMAGE)
        self.sent, self.skipped = None, []

    def start(self):
        remove("kodo-job=" + self.job)  # this one, or a lost worker's
        self.sent = None
        files = self.manifests()
        setup = self.setup_command(files)
        self._run("bridge" if setup else "none")
        code, text = 0, "Aucune dépendance à installer"
        if setup:
            try:
                with tempfile.TemporaryFile() as buf:
                    with tarfile.open(fileobj=buf, mode="w") as tar:
                        for path, body in files.items():
                            info = tarfile.TarInfo(path)
                            info.size = len(body.encode())
                            tar.addfile(info, io.BytesIO(body.encode()))
                    buf.seek(0)
                    self._docker("exec", "-i", "-u", INSTALLER, self.name,
                                 "tar", "-xf", "-", "-C", "/work", stdin=buf)  # fmt: skip
                code, text = self.exec(setup, 420, INSTALLER)
                self._as(INSTALLER, "find /tmp /dev/shm -mindepth 1 -delete")
                # Leave the dependencies only, in directories the agent can write to.
                self._docker(
                    "exec", "-u", INSTALLER, self.name, "sh", "-c",
                    "find /work -name node_modules -prune -o -name .kodo-venv -prune -o -type f -exec rm -f {} + ; "
                    "find /work -mindepth 1 \\( -name node_modules -o -name .kodo-venv \\) -prune -o -type d -exec chmod 1777 {} + ; "
                    # Docker may start commands with umask 0.
                    "find /work \\( -name node_modules -o -name .kodo-venv \\) -prune -exec chmod -R go-w {} +",
                )  # fmt: skip
            finally:
                self._docker("network", "disconnect", "-f", "bridge", self.name)
        self.sync()
        if setup:
            text = f"$ {setup}\n{text}"
        return code or bool(self.skipped), "\n".join(self.skipped + [text])

    def _run(self, network):
        subprocess.run(
            run_args(self.name, self.image, network, self.job),
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip

    def _docker(self, *args, stdin=None):
        subprocess.run(
            ["docker", *args], stdin=stdin, check=True, capture_output=True, timeout=120
        )

    def alive(self):
        r = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", self.name],
            capture_output=True, text=True, timeout=15,
        )  # fmt: skip
        return r.stdout.strip() == "true"

    def _base(self, path):
        """Content at the base commit, whatever the agent changed since."""
        if path in self.ws.originals:
            return self.ws.originals[path]
        try:
            return self.ws._text(path)
        except ValueError:
            return None

    def manifests(self):
        """Files needed to install, reduced to plain registry packages. What cannot be
        installed is noted in `skipped`; the rest of the project still is."""
        out, self.skipped = {}, []
        for d in DIRS:
            try:
                out |= self._npm(d)
            except ValueError as e:
                self.skipped.append(str(e))
        try:
            reqs = [f for f in REQUIREMENTS if self._base(f) is not None]
            rows = {f: self._requirements(f) for f in reqs}
            # requirements.txt, when there is one, is how the project is installed.
            if not reqs:
                rows = {PYPROJECT: self._pyproject()}
            out |= {f: "\n".join(r) + "\n" for f, r in rows.items() if r}
        except ValueError as e:
            self.skipped.append(str(e))
        return out

    def _npm(self, d):
        lock, package = (
            self._base(d + "package-lock.json"),
            self._base(d + "package.json"),
        )
        if not package:
            return {}
        try:
            root = json.loads(package)
            wanted = root.get("dependencies") or root.get("devDependencies")
            if not lock:
                if wanted:
                    raise ValueError(NO_LOCK)
                return {}
            packages = dict(json.loads(lock)["packages"])
            if not packages.get(""):
                raise KeyError("")
            for name, p in packages.items():
                url, version = p.get("resolved"), p.get("version")
                if p.get("link"):
                    continue
                installed = "node_modules/" in name and not p.get("inBundle")
                if (
                    (url or installed) and not str(url).startswith(REGISTRY)
                ) or not re.fullmatch(r"v?\d[\w.+-]*", str(version or "0")):
                    raise ValueError(f"Dépendance npm hors du registre public : {name}")
                self._specs(p)
            out = {d + "package-lock.json": lock, d + "package.json": package}
            for path in self.ws.paths():
                if path.startswith(d) and path.endswith("/package.json"):
                    out[path] = self._base(path) or "{}"
            for path, body in out.items():
                if path.endswith("package.json"):
                    self._specs(json.loads(body))
            return out
        except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
            raise ValueError(f"{d}package-lock.json illisible ou trop ancien") from None

    def _specs(self, package):
        """npm also downloads from a URL or a git address given as a version."""

        def walk(value):
            if isinstance(value, dict):
                for v in value.values():
                    walk(v)
            elif isinstance(value, str) and not NPM_SPEC.fullmatch(value):
                raise ValueError(
                    "Dépendance npm hors du registre public : " + value[:80]
                )

        for key in ("dependencies", "devDependencies", "optionalDependencies",
                    "peerDependencies", "overrides"):  # fmt: skip
            walk(package.get(key) or {})

    def _pyproject(self):
        """Dependencies of pyproject.toml, with its test and dev groups."""
        try:
            data = tomllib.loads(self._base("pyproject.toml") or "")
            project = data.get("project", {})
            extras = project.get("optional-dependencies", {})
            groups = data.get("dependency-groups", {})
            own = re.sub(r"[-_.]+", "-", project.get("name", "")).lower()
            rows, seen = [], set()

            def add(table, key):
                if (id(table), key) in seen:
                    return
                seen.add((id(table), key))
                for row in table.get(key, []):
                    if isinstance(row, dict):
                        add(groups, row.get("include-group"))
                        continue
                    m = re.match(r"\s*([\w.-]+)\s*(?:\[([^\]]*)\])?", row)
                    if m and own and re.sub(r"[-_.]+", "-", m[1]).lower() == own:
                        # `me[test]`: the project's own extras, never a public package.
                        for extra in (m[2] or "").split(","):
                            add(extras, extra.strip())
                    else:
                        rows.append(row.strip())

            add(project, "dependencies")
            for key in ("test", "tests", "testing", "dev"):
                add(extras, key)
                add(groups, key)
            poetry = data.get("tool", {}).get("poetry", {}).get("dependencies")
        except (tomllib.TOMLDecodeError, AttributeError, TypeError):
            raise ValueError("pyproject.toml illisible") from None
        if poetry and not rows:
            raise ValueError("Dépendances Poetry non prises en charge")
        for row in rows:
            if not PACKAGE.fullmatch(row):
                raise ValueError("Dépendance Python non standard refusée : " + row[:80])
        return rows

    def _requirements(self, path, depth=0):
        body = self._base(path)
        if body is None or depth > 4:
            raise ValueError("Fichier de dépendances introuvable : " + path)
        rows = []
        for line in body.replace("\\\n", " ").split("\n"):
            line = re.sub(r"(?:^|\s)#.*", "", line)
            line = re.sub(r"\s--hash=\S+", "", line).strip()
            if not line:
                continue
            m = re.fullmatch(r"(?:-r|--requirement)[ =]*([\w./-]+)", line)
            if m:
                rows += self._requirements(
                    workspace.check(str(PurePosixPath(path).parent / m[1])), depth + 1
                )
            elif PACKAGE.fullmatch(line):
                rows.append(line)
            else:
                raise ValueError(
                    "Dépendance Python non standard refusée : " + line[:80]
                )
        return rows

    def changed_manifests(self):
        names = ("package.json", "package-lock.json", "requirements", "pyproject.toml")
        return [
            p for p in self.ws.changes
            if p.split("/")[-1].startswith(names) or p.startswith("requirements/")
        ]  # fmt: skip

    def changed_checks(self):
        """Tests or test commands edited by the mission: the reviewer must know."""
        return [p for p in self.ws.changes if CHECKS.search(p)] + [
            p for p in self.ws.changes
            if p.endswith("package.json") and _scripts(self._base(p)) != _scripts(self.ws.changes[p])
        ]  # fmt: skip

    @staticmethod
    def setup_command(files):
        """Fixed commands, never taken from the repository. No lifecycle script runs."""
        cmds = [
            f"(cd ./{d} && npm ci --ignore-scripts --no-audit --no-fund --registry={REGISTRY})"
            for d in DIRS
            if d + "package-lock.json" in files
        ]
        reqs = [f for f in (*REQUIREMENTS, PYPROJECT) if f in files]
        if reqs:
            cmds.append(
                "python3 -m venv --system-site-packages .kodo-venv && pip install -q --only-binary=:all: "
                + " ".join("-r " + f for f in reqs)
            )
        return " && ".join(cmds)

    def reset(self):
        """Erase whatever the agent's commands left, then copy the draft again."""
        if not self.wipe():
            return self.start()
        self.sync()
        return 0, ""

    def _as(self, user, command):
        return subprocess.run(
            ["docker", "exec", "-u", user, self.name, "sh", "-c", command],
            capture_output=True, timeout=120,
        ).returncode  # fmt: skip

    def wipe(self):
        self._as(AGENT, "kill -9 -1")
        self._as(AGENT, CLEAN)
        self._as(INSTALLER, CLEAN)
        self.sent = None
        return self._as(INSTALLER, LEFT) == 0

    def python(self):
        r = self.ws.root
        return (r / "pyproject.toml").is_file() or any(
            next(r.glob(g), None) for g in ("test_*.py", "tests/test_*.py")
        )

    def sync(self, base=False):
        """Mirror the workspace, or its base commit, without private files."""
        try:
            self._copy(base)
        except subprocess.CalledProcessError:
            # A command left something in the way of a file, e.g. turned a folder into one.
            if not self.wipe():
                raise ValueError("Conteneur inutilisable, à recréer") from None
            self._copy(base)

    def _copy(self, base):
        originals = self.ws.originals if base else {}
        with tempfile.TemporaryFile() as buf:
            with tarfile.open(fileobj=buf, mode="w") as tar:
                for f in sorted(self.ws.root.rglob("*")):
                    rel = f.relative_to(self.ws.root).as_posix()
                    if (
                        f.is_file()
                        and rel not in originals
                        and not workspace.PRIVATE.search(rel)
                    ):
                        tar.add(f, rel, recursive=False)
                for rel, body in originals.items():
                    if body is not None:
                        info = tarfile.TarInfo(rel)
                        info.size = len(body.encode())
                        # Edits keep the mode; only a deleted file has to be guessed.
                        script = body.startswith("#!")
                        gone = not (self.ws.root / rel).is_file()
                        runs = script if gone else self.ws.executable(rel)
                        info.mode = 0o755 if runs else 0o644
                        tar.addfile(info, io.BytesIO(body.encode()))
            buf.seek(0)
            gone = [
                p for p, body in (self.sent or {}).items()
                if p not in self.ws.changes or self.ws.changes[p] is None
            ] + [p for p, body in self.ws.changes.items() if body is None]  # fmt: skip
            if gone:
                subprocess.run(
                    ["docker", "exec", "-u", AGENT, self.name, "rm", "-f", "--", *gone],
                    capture_output=True, timeout=30,
                )  # fmt: skip
            subprocess.run(
                ["docker", "exec", "-i", "-u", AGENT, self.name, "tar", "-xf", "-", "-C", "/work", "--no-same-owner"],
                stdin=buf, check=True, capture_output=True, timeout=120,
            )  # fmt: skip
        self.sent = dict(self.ws.changes)

    def exec(self, command, limit=180, user=AGENT):
        """Run a shell command. Returns (exit code, masked output tail)."""
        proc = subprocess.Popen(
            ["docker", "exec", "-u", user, self.name, "timeout", "-k", "5", str(int(limit)), "sh", "-c", "umask 022\n" + command],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )  # fmt: skip
        buf, pending, last, shown = b"", b"", time.monotonic(), 0
        show = gateway.stream_filter(self.emit)
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    self.guard()
                    chunk = b""
                    if sel.select(0.5):
                        chunk = os.read(proc.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        buf = (buf + chunk)[-60000:]
                        pending = (pending + chunk)[-3000:]
                    if pending and time.monotonic() - last > 1:
                        cut = pending.rfind(b"\n") + 1
                        if cut and shown <= 400:
                            shown += pending[:cut].count(b"\n")
                            if shown > 400:
                                self.emit("… affichage limité, la commande continue …")
                            else:
                                show(pending[:cut].decode(errors="replace"))
                            pending, last = pending[cut:], time.monotonic()
            code = proc.wait(timeout=10)
        except BaseException:
            self.close()  # cancels the whole process tree
            proc.kill()
            raise
        if pending.strip():
            show(pending.decode(errors="replace"))
        text = gateway.redact(
            re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", buf.decode(errors="replace")).replace(
                "\0", ""
            )
        )
        if len(text) > 12000:
            text = text[:3000] + "\n… sortie tronquée …\n" + text[-9000:]
        if code == 124:
            text += f"\n[Interrompu après {int(limit)} s]"
        return code, text

    def tests(self, cfg, base=False):
        """Test commands: project policy first, then what the repository declares,
        now or at the base commit."""
        if cfg.get("test_commands"):
            return list(cfg["test_commands"])
        root, cmds = self.ws.root, []
        for d in DIRS:
            f = root / d / "package.json"
            if base:
                body = self._base(d + "package.json")
            else:
                body = f.read_text() if f.is_file() else None
            scripts = _scripts(body) or {}
            for s in ("typecheck", "lint", "test"):
                body = str(scripts.get(s, ""))
                if body and "no test specified" not in body:
                    cmds.append((f"cd {d} && " if d else "") + "npm run " + s)
        if self.python() or base:
            cmds.append("python -m pytest -q -p no:cacheprovider")
        return cmds

    def close(self):
        subprocess.run(
            ["docker", "rm", "-f", self.name], capture_output=True, timeout=30
        )


def sweep():
    """Remove containers left behind by a crashed worker."""
    remove("kodo=1")


def remove(label):
    ids = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "label=" + label],
        capture_output=True, text=True, timeout=15,
    ).stdout.split()  # fmt: skip
    if ids:
        subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=60)
