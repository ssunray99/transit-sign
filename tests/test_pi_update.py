"""The Pi's update script (pi/update.sh), run against a pretend GitHub repo and a pretend
sign in a temporary folder. System commands (systemctl, runuser, curl, pip) are faked;
git is real."""
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (shutil.which("git") and shutil.which("bash")), reason="needs git and bash")


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main",
                           *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def pi(tmp_path):
    origin = tmp_path / "origin"                     # stands in for GitHub
    (origin / "pi").mkdir(parents=True)
    for f in ("update.sh", "services.sh"):
        shutil.copy(ROOT / "pi" / f, origin / "pi" / f)
    (origin / "requirements.txt").write_text("fastapi\n")
    (origin / ".gitignore").write_text(".venv/\n.update-*\n")
    git(origin, "init", "-q")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "v1")
    git(origin, "branch", "stable")

    sign = tmp_path / "sign"                         # stands in for the Pi's checkout
    git(tmp_path, "clone", "-q", str(origin), str(sign))

    log = tmp_path / "log"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    stubs = {
        "runuser": 'shift 3; exec "$@"',             # runuser -u USER -- cmd...
        "systemctl": f'echo "systemctl $*" >> "{log}"',
        "sleep": "exit 0",
        "curl": 'exit "${FAKE_CURL_EXIT:-0}"',        # the health check
    }
    for name, body in stubs.items():
        p = bin_ / name
        p.write_text(f"#!/bin/sh\n{body}\n")
        p.chmod(0o755)
    venv_bin = sign / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "pip").write_text(f'#!/bin/sh\necho "pip $*" >> "{log}"\n')
    (venv_bin / "pip").chmod(0o755)
    units = tmp_path / "units"
    units.mkdir()

    def run(**env):
        if log.exists():
            log.unlink()
        e = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "SYSTEMD_UNIT_DIR": str(units),
             "HEALTH_TRIES": "2", **env}
        out = subprocess.run(["bash", str(sign / "pi" / "update.sh")], env=e, capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        return out.stdout, (log.read_text() if log.exists() else "")

    def commit(msg, release=True):
        """A new commit on main; release=True also moves stable, as GitHub does after tests pass."""
        (origin / "VERSION").write_text(msg)
        git(origin, "add", "-A")
        git(origin, "commit", "-qm", msg)
        if release:
            git(origin, "branch", "-f", "stable", "main")
        return git(origin, "rev-parse", "HEAD")

    def status():
        return dict(line.split("=", 1) for line in (sign / ".update-status").read_text().splitlines())

    return SimpleNamespace(origin=origin, sign=sign, run=run, commit=commit, status=status,
                           head=lambda: git(sign, "rev-parse", "HEAD"))


def test_installs_a_tested_version_and_restarts(pi):
    v2 = pi.commit("v2")
    out, log = pi.run()
    assert pi.head() == v2
    assert pi.status()["result"] == "ok"
    assert "pip install" in log
    assert "systemctl restart transit-sign-app.service" in log
    assert "systemctl restart transit-sign.service" in log


def test_ignores_changes_that_have_not_passed_the_tests(pi):
    v1 = pi.head()
    pi.commit("v2 untested", release=False)
    pi.run()
    assert pi.head() == v1
    assert pi.status()["result"] == "up_to_date"


def test_rolls_back_a_broken_version_and_skips_it_later(pi):
    v1 = pi.head()
    v2 = pi.commit("v2 broken")
    out, log = pi.run(FAKE_CURL_EXIT="7")            # the sign doesn't answer after updating
    assert pi.head() == v1
    assert pi.status()["result"] == "rolled_back"
    assert (pi.sign / ".update-bad").read_text().split() == [v2]
    assert "systemctl restart transit-sign.service" in log  # fresh browser on the old version

    pi.run()                                         # next night: same broken version on offer
    assert pi.head() == v1 and pi.status()["result"] == "skipped"

    v3 = pi.commit("v3 fixed")                       # a fix arrives
    pi.run()
    assert pi.head() == v3 and pi.status()["result"] == "ok"


def test_without_a_stable_branch_uses_main(pi):
    git(pi.origin, "branch", "-D", "stable")
    v2 = pi.commit("v2", release=False)
    out, _ = pi.run()
    assert "using main" in out
    assert pi.head() == v2


def test_offline_keeps_the_current_version(pi):
    v1 = pi.head()
    pi.commit("v2")
    git(pi.sign, "remote", "set-url", "origin", str(pi.origin.parent / "nowhere"))
    pi.run()
    assert pi.head() == v1
    assert pi.status()["result"] == "offline"


def test_update_button_request_is_cleared(pi):
    (pi.sign / ".update-request").write_text("x")
    pi.run()
    assert not (pi.sign / ".update-request").exists()


@pytest.mark.parametrize("env, result, rebooted", [
    ({"FAKE_UPDATES": "0"}, "up_to_date", False),
    ({"FAKE_UPDATES": "7"}, "installed", True),
    ({"FAKE_UPDATES": "7", "FAKE_FAIL": "1"}, "failed", False),
    ({"FAKE_OFFLINE": "1"}, "offline", False),
])
def test_os_update_records_its_result(tmp_path, env, result, rebooted):
    (tmp_path / "pi").mkdir()
    shutil.copy(ROOT / "pi" / "os-update.sh", tmp_path / "pi" / "os-update.sh")
    log = tmp_path / "log"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "apt-get").write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  *" -s upgrade"*) i=0; while [ $i -lt "${FAKE_UPDATES:-0}" ]; do echo "Inst p$i"; i=$((i+1)); done ;;\n'
        '  *" -y upgrade"*) [ -n "$FAKE_FAIL" ] && exit 100 ;;\n'
        '  *" update"*) [ -n "$FAKE_OFFLINE" ] && exit 100 ;;\n'
        "esac\nexit 0\n")
    (bin_ / "systemctl").write_text(f'#!/bin/sh\necho "systemctl $*" >> "{log}"\n')
    for f in bin_.iterdir():
        f.chmod(0o755)
    subprocess.run(["bash", str(tmp_path / "pi" / "os-update.sh")], capture_output=True, text=True,
                   env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", **env})
    st = dict(line.split("=", 1) for line in (tmp_path / ".os-update-status").read_text().splitlines())
    assert st["result"] == result
    assert ("systemctl reboot" in (log.read_text() if log.exists() else "")) == rebooted
