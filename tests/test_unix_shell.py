"""Linux and macOS: folders, variables and virtualenvs behave like they do in a real bash.

    python tests/test_unix_shell.py

Everything runs for real, in a throwaway home folder whose .bash_profile resets PATH (as Debian's /etc/profile and
macOS's path_helper do) and moves to another folder.
"""

import io
import os
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout

if os.name == "nt":
    print("unix shell: skipped (Windows)")
    sys.exit(0)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
HOME = os.environ["HOME"] = os.path.realpath(tempfile.mkdtemp(prefix="jinni_unix_home_"))
os.environ["JINNI_HOME"] = os.path.join(HOME, ".jinni")
WORK = os.path.realpath(tempfile.mkdtemp(prefix="jinni_unix_"))
with open(os.path.join(HOME, ".bash_profile"), "w") as f:
    f.write(f"export PATH=/usr/local/bin:/usr/bin:/bin\nexport FROM_PROFILE=profile\ncd {HOME}\n")

from jinni.shell import Shell  # noqa: E402

fails, count = [], 0


def ok(cond, msg):
    global count
    count += 1
    if not cond:
        fails.append(msg)
        print("  FAIL", msg)


sh = Shell("bash", ai=False, dense=False)
ex = sh.executor


def run(line):
    """Type `line` at the prompt: -> (did it work, what Jinni printed)."""
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        sh.run_command(line)
    return ex.last_code == 0, out.getvalue()


def output(line):
    """What a program started from the prompt prints."""
    path = os.path.join(HOME, "out.txt")
    run(f"{{ {line}\n}} > '{path}' 2>&1")
    with open(path) as f:
        return f.read().strip()


def at(*parts):
    return os.getcwd() == os.path.join(WORK, *parts)


def mkdir(*parts):
    path = os.path.join(WORK, *parts)
    os.makedirs(path, exist_ok=True)
    return path


# ---------------- folders you can't enter, and folders that disappear
os.chdir(WORK)
mkdir("a")
locked = mkdir("locked")
os.chmod(locked, 0)
run("cd a")
run("cd ..")
if os.geteuid() != 0:   # root may enter anything
    good, said = run("cd locked")
    ok(not good and "permission denied" in said, f"a folder you may not enter: {said!r}")
    ok(at(), "you stay where you were")
    run("cd -")
    ok(at("a"), "a failed cd doesn't change what `cd -` goes back to")
os.chmod(locked, 0o700)

os.chdir(mkdir("gone", "deeper"))
ex.check_cwd()
good, said = run(f"rm -r '{WORK}/gone'")
ok(good and at() and "is gone" in said, f"your folder was deleted: moved to the closest one left ({os.getcwd()}, {said!r})")
os.chdir(mkdir("gone"))
ex.check_cwd()
os.rmdir(os.path.join(WORK, "gone"))
ok(ex.check_cwd() == WORK, "deleted by another program")
ok(ex.check_cwd() is None, "said once")

print(f"\nunix shell: {count - len(fails)}/{count} checks passed")
sys.exit(1 if fails else 0)
