"""Project awareness, environment checks, auto-fixes, next-command prediction and memory analogy."""

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["JINNI_HOME"] = tempfile.mkdtemp(prefix="jinni_ctx_")

from jinni.engine import adapt_memory  # noqa: E402
from jinni.habits import Sequences, suggest_fix  # noqa: E402
from jinni.shell import Shell  # noqa: E402

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FAIL", msg)


def mk(files: dict) -> str:
    d = tempfile.mkdtemp(prefix="proj_")
    for name, content in files.items():
        p = os.path.join(d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
    return d


sh = Shell("ps", ai=False)
sh.retriever.start_dense().join()
old = os.getcwd()


def top(query, cwd, n=1):
    os.chdir(cwd)
    try:
        return [c.command for c in sh.suggest(query)[:n]]
    finally:
        os.chdir(old)


# ---------------- node project (pnpm, scripts, no node_modules)
node = mk({"package.json": json.dumps({"name": "web", "scripts": {"dev": "vite", "build": "vite build",
                                                                  "test": "vitest", "db:seed": "node seed.js"},
                                       "devDependencies": {"vite": "5"}}),
           "pnpm-lock.yaml": "", "README.md": "# Web\n\n## Seeding\n```bash\npnpm run db:seed\n```\n"})
check(top("start the dev server", node) == ["pnpm run dev"], f"node dev: {top('start the dev server', node, 3)}")
check(top("run the tests", node) == ["pnpm run test"], f"node test: {top('run the tests', node, 3)}")
check(top("install dependencies", node) == ["pnpm install"], f"node install: {top('install dependencies', node, 3)}")
check("pnpm run db:seed" in top("seed the database", node, 2), f"script seed: {top('seed the database', node, 3)}")
os.chdir(node)
pred = [c.command for c in sh.predict_next()]
os.chdir(old)
check(pred and pred[0] == "pnpm install", f"fresh clone predicts install first: {pred}")

# ---------------- python project with a venv + fastapi
py = mk({"requirements.txt": "fastapi\nuvicorn\npytest\n", "main.py": "app = None\n", ".venv/pyvenv.cfg": "home = x\n",
         "tests/test_x.py": ""})
check(top("start the server", py) == [r".\.venv\Scripts\python -m uvicorn main:app --reload"],
      f"fastapi: {top('start the server', py, 3)}")
check(top("activate the virtual environment", py) == [r".\.venv\Scripts\Activate.ps1"],
      f"venv: {top('activate the virtual environment', py, 3)}")
check(top("run the tests", py) == [r".\.venv\Scripts\python -m pytest"], f"pytest: {top('run the tests', py, 3)}")
check(top("install requests", py) == ["pip install requests"], f"specific package wins: {top('install requests', py, 3)}")

# ---------------- compose + Makefile
dc = mk({"docker-compose.yml": "services:\n  web:\n    image: nginx\n  db:\n    image: postgres\n",
         "Makefile": "build:\n\techo b\ndeploy: build\n\techo d\n.PHONY: build\n"})
check(top("show logs of db", dc) == ["docker compose logs -f db"], f"compose logs: {top('show logs of db', dc, 3)}")
check(top("start everything", dc) == ["docker compose up"], f"compose up: {top('start everything', dc, 3)}")
check(top("deploy", dc) == ["make deploy"], f"make: {top('deploy', dc, 3)}")
check(sh.context.project(dc)[0].summary().startswith("compose: web, db"), sh.context.project(dc)[0].summary())

# ---------------- C / C++: finds the source file and names the program after it
cp = mk({"hello.cpp": "int main(){}"})
check(top("g++ compile", cp) == ["g++ -std=c++17 -Wall -g hello.cpp -o hello.exe"], f"g++: {top('g++ compile', cp, 3)}")
check(top("compile and run my c++ program", cp) == ["g++ -std=c++17 -Wall -g hello.cpp -o hello.exe; if ($?) { .\\hello.exe }"],
      f"g++ run: {top('compile and run my c++ program', cp, 3)}")
check("cpp" in sh.context.project(cp)[0].kinds, "loose .cpp tags the folder as cpp")
cm = mk({"CMakeLists.txt": "project(x)", "src/main.cpp": ""})
check(top("build the project", cm) == ["cmake --build build"], f"cmake: {top('build the project', cm, 3)}")

# ---------------- the original bug: docker version must not give the python version
sh.memory.record("check python version", "python --version", "ps", "Print the installed version of python", old)
sh.retriever.refresh_memory()
for q in ("docker version", "check docker version", "what docker version do i have"):
    check(top(q, old) == ["docker --version"], f"{q!r} -> {top(q, old, 3)}")
check(top("check python version", old) == ["python --version"], "memory still wins for the same request")
c, cm, pen = adapt_memory("kill chrome", "kill firefox", "taskkill /im chrome.exe /f", "Kill chrome")
check(c == "taskkill /im firefox.exe /f" and cm == "Kill firefox", f"analogy: {c} / {cm}")
check(adapt_memory("open my notes", "delete all logs", "notepad notes.txt", "")[2] > 0.3, "unrelated memory penalised")

# ---------------- fixes
d = mk({"run.py": "", "test/x": ""})
ex, uc = sh.executor, sh.usercmds


def fix(cmd):
    f = suggest_fix(cmd, d, ex, uc)
    return f.command if f else None


check(fix("gti status") == "git status", f"typo program: {fix('gti status')}")
check(fix("git stauts") == "git status", f"git sub: {fix('git stauts')}")
check(fix("python rnu.py") == "python run.py", f"file: {fix('python rnu.py')}")
check(fix("cd tset") == "cd test", f"cd: {fix('cd tset')}")
check(fix("git status") is None, "no fix for a valid command")

# ---------------- next-command prediction
seq = Sequences(os.path.join(os.environ["JINNI_HOME"], "seq.json"))
for _ in range(3):
    seq.record(None, "git add .", d)
    seq.record("git add .", 'git commit -m "wip"', d)
    seq.record('git commit -m "wip"', "git push", d)
p = seq.predict("git add .", d)
check(p and p[0][0] == 'git commit -m "wip"', f"next after add: {p[:2]}")
check(seq.predict('git commit -m "wip"', d)[0][0] == "git push", "next after commit")

print("context:", "all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
