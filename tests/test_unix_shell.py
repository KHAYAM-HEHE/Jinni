"""Linux and macOS: folders, variables and virtualenvs behave like they do in a real bash.

    python tests/test_unix_shell.py

Everything runs for real, in a throwaway home folder whose .bash_profile resets PATH (as Debian's /etc/profile and
macOS's path_helper do) and moves to another folder.
"""

import io
import os
import shutil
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

# ---------------- what you set at the prompt survives the profile files, which every command reads again
os.chdir(WORK)
venv = mkdir("my venv", "bin")
open(os.path.join(venv, "activate"), "w").close()
with open(os.path.join(venv, "python3"), "w") as f:
    f.write("#!/bin/sh\necho the venv\n")
os.chmod(os.path.join(venv, "python3"), 0o755)
run("source 'my venv/bin/activate'")
ok(output("python3") == "the venv", "an activated virtualenv is the one that runs")
ok(output("echo $VIRTUAL_ENV") == os.path.dirname(venv), "VIRTUAL_ENV is set")
run("deactivate")
ok(output("echo $VIRTUAL_ENV") == "" and output("command -v python3") != os.path.join(venv, "python3"), "deactivate")
run("export PATH=/my/tools:$PATH")
ok(output("echo $PATH").startswith("/my/tools:"), "export PATH")
run("export FROM_PROFILE='mine; $(echo no)'")
ok(output('echo "$FROM_PROFILE"') == "mine; $(echo no)", "a variable the profile sets too")
ok("_JINNI_FROM_PROFILE" not in output("env"), "no leftovers in the environment")
run("unset FROM_PROFILE")
ok(output('echo "[$FROM_PROFILE]"') == "[]", "unset")
run("export JT_TOKEN=abc123")
ok("abc123" not in output("ps -o args= -p $$ -p $PPID"), "values stay off the command line, where other users can see them")

# ---------------- cd inside a longer command
os.chdir(WORK)
run("mkdir -p new/inner && cd new")
ok(at("new"), "`mkdir x && cd x` (Jinni's own 'create a folder and go into it')")
run("cd inner; false")
ok(at("new", "inner") and ex.last_code == 1, "a later step failing doesn't undo the cd")
run("cd -")
ok(at("new"), "`cd -` knows about it")
ok(output("cd - >/dev/null && pwd").endswith("inner"), "and `cd -` in a longer command goes to the same place")
os.chdir(WORK)
run("(cd new; true); true")
ok(at(), "a cd in a subshell stays there")
run("true")
ok(at(), "a cd in .bash_profile doesn't move you")
for line, code in (("cd new; exit 7", 7), ("exec sh -c 'exit 3'", 3), ("if", 2), ("true # a comment", 0), ("sh -c 'kill -9 $$'", 137)):
    os.chdir(WORK)
    run(line)
    ok(ex.last_code == code, f"exit code of {line!r}: {ex.last_code}")
os.chdir(WORK)
ok(output("cat <<'EOF'\nit's $HOME\nEOF") == "it's $HOME", "a heredoc")
odd = mkdir("it's $(x); y\u00e9")
run('mkdir -p t && cd "it\'s \\$(x); y\u00e9"')
ok(os.getcwd() == odd, "an oddly named folder")
run("cd .. && true")
ok(at() and output("pwd") == WORK, "and back out of it")
t = tempfile.gettempdir()
before = {n for n in os.listdir(t) if n.startswith("jinni_")}
run("cd new && true")
ok({n for n in os.listdir(t) if n.startswith("jinni_")} <= before, "no temporary files left behind")

# ---------------- words only bash can work out
os.chdir(WORK)
mkdir("My Folder")
mkdir("src-main")
os.environ["JT_DIR"] = "new"
for line, where in ((r"cd My\ Folder", "My Folder"), ("cd $(echo new)", "new"), ("cd `echo new`", "new"), ("cd src*", "src-main"),
                    ("cd ${JT_DIR}", "new"), ("cd $JT_DIR/inner", "new/inner"), ('cd "My Folder"', "My Folder"),
                    ("cd My Folder", "My Folder"), ("cd $PWD/new", "new")):
    os.chdir(WORK)
    run(line)
    ok(at(*where.split("/")), f"{line}: {os.getcwd()}")
os.chdir(WORK)
good, _ = run("cd $(echo nowhere)")
ok(not good and at(), "a cd bash refuses")
for line, want in (("export JA=1 JB=2", "1|2"), ('export JA="x y" JB=\'$z\'', "x y|$z"), ("export JA=$(echo hi)", "hi|"),
                   ("export JA=$JT_NOT_SET:/x", ":/x|"), ("export JA=~/bin", HOME + "/bin|"), (r"export JA=a\ b", "a b|"),
                   ("export JA=1 && export JB=2", "1|"), ("export JA='it'\\''s'", "it's|"), ('export JA="$HOME/x"', HOME + "/x|"),
                   ("export JA=$(printf 'two\nlines')", "two\nlines|"), ("export JA= JB=2", "|2"),
                   ("export JA=1 # JB=2", "1|")):
    run("unset JA JB")
    ok("JA" not in os.environ and "JB" not in os.environ, "unset takes several names")
    run(line)
    got = output('echo "$JA|$JB"')
    ok(got == want, f"{line}: {got!r}")

# ---------------- pushd and popd
os.chdir(WORK)
run("pushd new")
run("pushd inner")
ok(at("new", "inner"), "pushd goes there")
run("pushd")
ok(at("new"), "a bare pushd swaps")
run("pushd")
run("popd")
ok(at("new"), "popd goes back")
run("popd")
ok(at(), "and back again")
good, said = run("popd")
ok(not good and at() and "stack empty" in said, f"nothing left to pop: {said!r}")

# ---------------- cmd and PowerShell names aren't commands here
os.chdir(mkdir("files"))
open("notes.txt", "w").close()
for word in ("copy", "xcopy", "gci", "robocopy"):
    ok(ex.available(word) == bool(shutil.which(word)), f"available({word!r})")
ok(ex.available("cp") and ex.available("export"), "programs and builtins are")
found = [c.command for c in sh.suggest("copy notes.txt backup.txt")]
ok(found[:1] == ["cp notes.txt backup.txt"] and ("copy notes.txt backup.txt" not in found or shutil.which("copy")), f"suggestions: {found}")

print(f"\nunix shell: {count - len(fails)}/{count} checks passed")
sys.exit(1 if fails else 0)
