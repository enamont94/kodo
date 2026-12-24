"""One disposable, unprivileged, offline container per mission (worker only)."""

import json
import os
import re
import selectors
import shutil
import subprocess
import tarfile
import tempfile
import time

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


def run_args(name, image, network):
    return [
        "docker", "run", "-d", "--rm", "--init", "--pull=never",
        "--name", name,
        "--label", "kodo=1",
        "--network", network,
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=512",
        "--cpus=2",
        "--memory=3g",
        "--memory-swap=3g",
        "--user=65534:65534",
        "--tmpfs", "/work:rw,exec,size=2g,mode=1777",
        "--tmpfs", "/tmp:rw,exec,size=512m,mode=1777",
        "-e", "HOME=/tmp",
        "-e", "CI=1",
        "-e", "PIP_DISABLE_PIP_VERSION_CHECK=1",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PATH=/work/.kodo-venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "-w", "/work",
        "--entrypoint", "sleep",
        image, "3600",
    ]  # fmt: skip


class Sandbox:
    """Dependencies are installed with registry access but without running any
    repository code; the network is then cut before the first command."""

    def __init__(self, job, ws, cfg, guard, emit):
        self.name = "kodo-" + re.sub(r"[^a-z0-9]", "", job["id"])[:32]
        self.ws, self.guard, self.emit = ws, guard, emit
        self.image = cfg.get("runner_image") or os.getenv("KODO_IMAGE", IMAGE)
        self.sent = None

    def start(self):
        self.close()
        network = "bridge" if self.setup_command() else "none"
        subprocess.run(
            run_args(self.name, self.image, network),
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip
        self.sync()
        try:
            if network == "bridge":
                return self.exec(self.setup_command(), 420)
            return 0, "Aucune dépendance à installer"
        finally:
            if network == "bridge":
                subprocess.run(
                    ["docker", "network", "disconnect", "-f", "bridge", self.name],
                    check=True, capture_output=True, timeout=20,
                )  # fmt: skip

    def setup_command(self):
        """Fixed commands, never taken from the repository. No lifecycle script runs."""
        root, cmds = self.ws.root, []
        for d in ("", "web/", "frontend/", "app/"):
            if (root / d / "package-lock.json").is_file():
                cmds.append(
                    f"(cd ./{d} && npm ci --ignore-scripts --no-audit --no-fund)"
                )
        reqs = [
            f
            for f in ("requirements.txt", "requirements-dev.txt")
            if (root / f).is_file()
        ]
        if reqs:
            cmds.append(
                "python3 -m venv --system-site-packages .kodo-venv && pip install -q --only-binary=:all: "
                + " ".join("-r " + f for f in reqs)
            )
        return " && ".join(cmds)

    def python(self):
        r = self.ws.root
        return (r / "pyproject.toml").is_file() or any(
            next(r.glob(g), None) for g in ("test_*.py", "tests/test_*.py")
        )

    def sync(self):
        """Mirror the workspace into the container, without private files."""
        with tempfile.TemporaryFile() as buf:
            with tarfile.open(fileobj=buf, mode="w") as tar:
                for f in sorted(self.ws.root.rglob("*")):
                    rel = f.relative_to(self.ws.root).as_posix()
                    if f.is_file() and not workspace.PRIVATE.search(rel):
                        tar.add(f, rel, recursive=False)
            buf.seek(0)
            gone = [
                p for p, body in (self.sent or {}).items()
                if p not in self.ws.changes or self.ws.changes[p] is None
            ] + [p for p, body in self.ws.changes.items() if body is None]  # fmt: skip
            if gone:
                subprocess.run(
                    ["docker", "exec", self.name, "rm", "-f", "--", *gone],
                    capture_output=True, timeout=30,
                )  # fmt: skip
            subprocess.run(
                ["docker", "exec", "-i", self.name, "tar", "-xf", "-", "-C", "/work", "--no-same-owner"],
                stdin=buf, check=True, capture_output=True, timeout=120,
            )  # fmt: skip
        self.sent = dict(self.ws.changes)

    def exec(self, command, limit=180):
        """Run a shell command. Returns (exit code, masked output tail)."""
        proc = subprocess.Popen(
            ["docker", "exec", self.name, "timeout", "-k", "5", str(int(limit)), "sh", "-c", command],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )  # fmt: skip
        buf, pending, last = b"", b"", time.monotonic()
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
                        if cut:
                            self.emit(pending[:cut].decode(errors="replace"))
                            pending, last = pending[cut:], time.monotonic()
            code = proc.wait(timeout=10)
        except BaseException:
            self.close()  # cancels the whole process tree
            proc.kill()
            raise
        if pending.strip():
            self.emit(pending.decode(errors="replace"))
        text = gateway.redact(
            re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", buf.decode(errors="replace"))
        )
        if len(text) > 12000:
            text = text[:3000] + "\n… sortie tronquée …\n" + text[-9000:]
        if code == 124:
            text += f"\n[Interrompu après {int(limit)} s]"
        return code, text

    def tests(self, cfg):
        """Test commands: project policy first, then what the repository declares."""
        if cfg.get("test_commands"):
            return list(cfg["test_commands"])
        root, cmds = self.ws.root, []
        for d in ("", "web/", "frontend/", "app/"):
            f = root / d / "package.json"
            if not f.is_file():
                continue
            try:
                scripts = json.loads(f.read_text()).get("scripts", {})
            except (ValueError, AttributeError):
                continue
            for s in ("typecheck", "lint", "test"):
                body = str(scripts.get(s, ""))
                if body and "no test specified" not in body:
                    cmds.append((f"cd {d} && " if d else "") + "npm run " + s)
        if self.python():
            cmds.append("python -m pytest -q -p no:cacheprovider")
        return cmds

    def close(self):
        subprocess.run(
            ["docker", "rm", "-f", self.name], capture_output=True, timeout=30
        )


def sweep():
    """Remove containers left behind by a crashed worker."""
    ids = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "label=kodo=1"],
        capture_output=True, text=True, timeout=15,
    ).stdout.split()  # fmt: skip
    if ids:
        subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=60)
