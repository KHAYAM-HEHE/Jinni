"""Run the recipes that *change* things for real, each in a fresh sandbox, and check what they did.

    python tests/test_write_recipes_run.py [ps|cmd|sh ...]

Every case: recipe id, slot values, then a check on the sandbox (and the command's output) afterwards.
Hello-world starters are also compiled / run with whatever toolchains are installed.
"""

import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jinni.executor import Executor  # noqa: E402
from jinni.kb import by_id  # noqa: E402
from jinni.slots import Filled, render  # noqa: E402

NOTES = "hello world\nsecond line\nhello again\n"


def sandbox() -> str:
    d = tempfile.mkdtemp(prefix="jinni_write_")
    os.makedirs(os.path.join(d, "sub"))
    os.makedirs(os.path.join(d, "backup"))
    os.makedirs(os.path.join(d, "emptydir"))
    with open(os.path.join(d, "t.csv"), "w", newline="\n") as f:
        f.write("name,size\nx,1\n")
    for p in ("notes.txt", os.path.join("sub", "copy.txt")):
        with open(os.path.join(d, p), "w", newline="\n") as f:
            f.write(NOTES)
    import zipfile  # a real zip (GNU tar's -a doesn't write one)
    with zipfile.ZipFile(os.path.join(d, "a.zip"), "w") as z:
        z.write(os.path.join(d, "notes.txt"), "notes.txt")
    return d


def read(d, *p):
    try:
        with open(os.path.join(d, *p), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


OUT = tempfile.mkdtemp(prefix="jinni_out_")

# id, values, check(sandbox, stdout) -> bool, flavors (None = all)
CASES = [
    ("mkdir_many", {"dirs": "a b c"}, lambda d, o: all(os.path.isdir(os.path.join(d, x)) for x in "abc"), None),
    ("cp_ext", {"ext": "txt", "dst": "backup"}, lambda d, o: read(d, "backup", "notes.txt") == NOTES, None),
    ("mv_ext", {"ext": "txt", "dst": "backup"},
     lambda d, o: read(d, "backup", "notes.txt") == NOTES and not os.path.exists(os.path.join(d, "notes.txt")), None),
    ("cp_all", {"dst": OUT}, lambda d, o: os.path.exists(os.path.join(OUT, "sub", "copy.txt")), None),
    ("backup_file", {"file": "notes.txt"}, lambda d, o: read(d, "notes.txt.bak") == NOTES, None),
    ("replace_text", {"old": "hello", "new": "bye", "file": "notes.txt"},
     lambda d, o: (read(d, "notes.txt") or "").startswith("bye world"), ("ps", "sh")),
    ("replace_ext", {"old": "hello", "new": "bye", "ext": "txt", "path": "."},
     lambda d, o: "bye again" in (read(d, "sub", "copy.txt") or ""), ("ps", "sh")),
    ("line_n", {"n": "2", "file": "notes.txt"}, lambda d, o: o.strip() == "second line", ("ps", "sh")),
    ("reverse_lines", {"file": "notes.txt"}, lambda d, o: o.strip().splitlines()[0].strip() == "hello again", ("ps", "sh")),
    ("unzip_all", {}, lambda d, o: read(d, "a", "notes.txt") is not None, None),
    ("mkdir_many", {"dirs": "src and tests"},
     lambda d, o: all(os.path.isdir(os.path.join(d, x)) for x in ("src", "tests"))
     and not os.path.exists(os.path.join(d, "and")), None),
    ("b64_file", {"file": "notes.txt"},
     lambda d, o: "aGVsbG8gd29ybGQ" in (o + (read(d, "notes.txt.b64") or "")), None),
    ("write_text", {"text": "hi there", "file": "w.txt"}, lambda d, o: (read(d, "w.txt") or "").strip() == "hi there", None),
    ("gitignore", {}, lambda d, o: "node_modules/" in (read(d, ".gitignore") or ""), None),
    ("find_empty_dirs", {"path": "."}, lambda d, o: "emptydir" in o, ("ps", "sh")),
    ("cd_up2", {}, lambda d, o: True, None),
    ("timer", {"secs": "1"}, lambda d, o: "time's up" in o, None),
    ("git_init_commit", {}, lambda d, o: os.path.isdir(os.path.join(d, ".git")), None),
    ("zip", {"src": "notes.txt", "archive": "out"}, lambda d, o: os.path.getsize(os.path.join(d, "out.zip")) > 0
     if os.path.exists(os.path.join(d, "out.zip")) else False, None),
    ("unzip", {"file": "a.zip", "path": "x"}, lambda d, o: read(d, "x", "notes.txt") == NOTES, ("ps", "cmd")),
    ("csv_to_json", {"file": "t.csv"}, lambda d, o: '"name"' in (read(d, "t.json") or ""), ("ps", "cmd")),
    ("touch", {"file": "notes.txt"}, lambda d, o: read(d, "notes.txt") == NOTES, ("cmd", "sh")),  # never truncates
]

NOISY = {"git_init_commit"}  # git prints harmless warnings (line endings) on stderr

# hello-world starters: (recipe, file it writes, how to build+run it, tool needed)
HELLO = [
    ("hello_c", "hello.c", "gcc hello.c -o hello_c && ./hello_c", "gcc"),
    ("hello_cpp", "hello.cpp", "g++ hello.cpp -o hello_cpp && ./hello_cpp", "g++"),
    ("hello_python", "hello.py", "python hello.py", "python"),
    ("hello_js", "hello.js", "node hello.js", "node"),
    ("hello_go", "main.go", "go run main.go", "go"),
    ("hello_java", "Main.java", "java Main.java", "java"),
    ("hello_rust", "main.rs", "rustc main.rs -o hello_rs.exe && ./hello_rs.exe", "rustc"),
]


def run(ex, flavor, cmd, cwd):
    env = dict(os.environ, GIT_AUTHOR_NAME="jinni", GIT_AUTHOR_EMAIL="jinni@example.invalid",
               GIT_COMMITTER_NAME="jinni", GIT_COMMITTER_EMAIL="jinni@example.invalid",
               WSLENV="GIT_AUTHOR_NAME/u:GIT_AUTHOR_EMAIL/u:GIT_COMMITTER_NAME/u:GIT_COMMITTER_EMAIL/u")
    p = subprocess.run(ex.argv(cmd, flavor), cwd=cwd, capture_output=True, text=True, timeout=120,
                       encoding="utf-8", errors="replace", env=env)
    return p.returncode, p.stdout or "", (p.stderr or "").strip()


def main():
    flavors = sys.argv[1:] or ["ps", "cmd", "sh"]
    total = 0
    for flavor in flavors:
        ex = Executor(flavor)
        if flavor == "sh" and not ex.bash_exe:
            print("skip sh: no bash")
            continue
        fails, n, skipped = [], 0, 0
        for eid, vals, ok, only in CASES:
            if only and flavor not in only:
                continue
            e = by_id(eid)
            if e is None:
                fails.append(f"{eid}: no such recipe")
                continue
            if not e.template(flavor):
                continue
            if eid == "git_init_commit" and not shutil.which("git"):
                skipped += 1
                continue
            values = {s: vals.get(s, e.slot_info(s)[1]) for s in e.slots(flavor)}
            cmd, _ = render(e, flavor, Filled(values, set(vals), []))
            d = sandbox()
            shutil.rmtree(OUT, ignore_errors=True)
            os.makedirs(OUT, exist_ok=True)
            n += 1
            try:
                code, out, err = run(ex, flavor, cmd, d)
            except subprocess.TimeoutExpired:
                code, out, err = -1, "", "timeout"
            if flavor == "sh" and code == 127:
                skipped += 1  # a tool this bash doesn't have (unzip, ...)
                continue
            if code != 0 or (flavor == "ps" and err and eid not in NOISY) or not ok(d, out):
                fails.append(f"{eid}: exit={code} {cmd[:100]}\n        out={out.strip()[:120]!r} err={err[:160]!r}")
        for eid, fname, build, tool in HELLO:
            e = by_id(eid)
            if not e or not e.template(flavor):
                continue
            d = tempfile.mkdtemp(prefix="jinni_hello_")
            cmd, _ = render(e, flavor, Filled({}, set(), []))
            n += 1
            code, out, err = run(ex, flavor, cmd, d)
            if code != 0 or not os.path.exists(os.path.join(d, fname)):
                fails.append(f"{eid}: writing {fname} failed: exit={code} {err[:160]!r}")
                continue
            have = shutil.which(tool) if flavor != "sh" else True
            if not have:
                skipped += 1
                continue
            sh = Executor("sh") if flavor == "sh" else None
            runner = build if flavor == "sh" else build.replace("./", ".\\").replace("&&", "&")
            if flavor == "sh":
                code, out, err = run(sh, "sh", runner, d)
            else:
                code, out, err = run(Executor("cmd"), "cmd", runner, d)
            if flavor == "sh" and code == 127:
                skipped += 1  # toolchain not installed inside bash
                continue
            if "hello world" not in out:
                fails.append(f"{eid}: {fname} didn't print hello world: exit={code} out={out[:80]!r} err={err[:200]!r}")
        print(f"[{flavor}] {n - len(fails)}/{n} write recipes did the right thing ({skipped} skipped: tool missing)")
        for f in fails:
            print("   FAIL", f)
        total += len(fails)
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
