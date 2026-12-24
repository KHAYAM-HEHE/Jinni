"""Project context: read the folder you're in and turn it into ready-made, project-specific commands.

Looks at package.json scripts (+ which package manager the lockfile says), Python projects (venv, requirements,
pyproject scripts, Django/FastAPI/Flask/Streamlit, tests), Dockerfile / docker compose services, Makefile and
justfile targets, Cargo, Go, .NET, Gradle/Maven, Flutter, and shell commands quoted in the README.

Each one becomes a `ProjCmd` with a few natural-language "texts" describing it. Those texts are embedded with the
same MiniLM/TF-IDF hybrid index as the knowledge base, so "start the server" finds `pnpm run dev` in a Vite project
and `python manage.py runserver` in a Django one.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field

from . import stacks
from .quoting import has_hidden, printable, quote
from .store import log

MARKERS = ("package.json", "pyproject.toml", "requirements.txt", "setup.py", "manage.py", "Dockerfile",
           "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", "Makefile", "makefile",
           "justfile", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "pubspec.yaml",
           "README.md", "readme.md", "README.rst", "CMakeLists.txt", "tests", "node_modules") + stacks.MARKER_FILES

SCRIPT_HINTS = {
    "dev": "start the dev server, run the app locally, start development mode, run it",
    "start": "start the app, run the project, launch it, run it",
    "serve": "serve the app, start the server",
    "build": "build the project, compile it, make a production build",
    "test": "run the tests, test the project, run unit tests",
    "lint": "lint the code, check code style, run the linter",
    "format": "format the code, prettify",
    "preview": "preview the production build",
    "typecheck": "type check the code",
    "deploy": "deploy the project",
    "watch": "watch for changes and rebuild",
    "e2e": "run end to end tests",
    "storybook": "start storybook",
    "clean": "clean build output",
}
ENTRY_NAMES = ("run", "main", "app", "start", "server", "index", "cli", "bot", "__main__")
README_LANGS = {"", "bash", "sh", "shell", "console", "powershell", "ps", "pwsh", "ps1", "cmd", "bat", "zsh", "terminal"}
README_TOOLS = {"npm", "pnpm", "yarn", "bun", "npx", "node", "python", "python3", "py", "pip", "pip3", "uv", "poetry",
                "docker", "make", "cargo", "go", "dotnet", "mvn", "gradle", "flutter", "dart", "git", "pytest", "uvicorn",
                "streamlit", "flask", "django-admin", "deno", "rustc", "java", "ruby", "bundle", "rails", "php",
                "composer", "jinni", "conda", "just", "cmake", "terraform", "kubectl", "helm", "ng", "vite", "next"}


@dataclass
class ProjCmd:
    cmds: dict            # flavor -> command; "*" = same for every shell
    comment: str
    texts: list[str]
    kind: str
    boost: float = 0.0    # things the folder says you probably need (e.g. node_modules missing)

    def command(self, flavor: str) -> str | None:
        return self.cmds.get(flavor) or self.cmds.get("*")


@dataclass
class Project:
    root: str
    pm: str = ""            # node package manager the lockfile says (npm/pnpm/yarn/bun)
    kinds: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)
    cmds: list[ProjCmd] = field(default_factory=list)

    def summary(self) -> str:
        if not self.kinds:
            return ""
        return " · ".join(self.facts[:4])


def _all(program: str, name: str) -> dict:
    """`program name` for every shell, with a file name from the project quoted for each."""
    return {f: f"{program} {quote(name, f, path=True)}" for f in ("ps", "cmd", "sh")}


def _read(path: str, limit: int = 200_000) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def _words(name: str) -> str:
    return re.sub(r"[:_\-./]+", " ", name).strip()


def _venv(root: str):
    for d in (".venv", "venv", "env", ".env", "virtualenv"):
        p = os.path.join(root, d)
        if os.path.isfile(os.path.join(p, "pyvenv.cfg")):
            return d
    return None


# ------------------------------------------------------------------ detectors

def _node(root: str, p: Project):
    pkg_path = os.path.join(root, "package.json")
    try:
        pkg = json.loads(_read(pkg_path))
    except (ValueError, TypeError):
        return
    pm = "npm"
    for lock, name in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"), ("bun.lock", "bun")):
        if os.path.exists(os.path.join(root, lock)):
            pm = name
    scripts = pkg.get("scripts") or {}
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    fw = next((f for f in ("next", "expo", "react-native", "vite", "react-scripts", "@angular/core", "nuxt", "svelte", "express", "electron",
                           "@nestjs/core", "astro", "remix") if f in deps), None)
    p.kinds.append("node")
    p.pm = pm
    p.facts.append(f"{pm} project" + (f" ({fw.split('/')[-1]})" if fw else "") +
                   (f" · scripts: {', '.join(list(scripts)[:5])}" if scripts else ""))
    for s, body in scripts.items():
        if not re.fullmatch(r"[\w@][\w@:./+-]*", s):
            continue  # an npm script name is text from the project: only plain names go on a command line
        run = f"{pm} run {s}" if pm != "yarn" else f"yarn {s}"
        hint = SCRIPT_HINTS.get(s.split(":")[0], "")
        p.cmds.append(ProjCmd({"*": run}, f"package.json script \"{s}\": {str(body)[:70]}",
                              [f"run {_words(s)}", _words(s), f"{_words(s)} script", hint, str(body)[:120]], "node"))
    if not os.path.isdir(os.path.join(root, "node_modules")) and (deps or scripts):
        p.cmds.append(ProjCmd({"*": f"{pm} install"}, "Install the dependencies (node_modules is missing here)",
                              ["install dependencies", "install packages", "set up the project", "npm install",
                               "get it running", "first time setup"], "node", boost=0.12))
    else:
        p.cmds.append(ProjCmd({"*": f"{pm} install"}, f"Install/refresh dependencies with {pm}",
                              ["install dependencies", "install packages", f"{pm} install"], "node"))
    if "expo" in deps:
        p.cmds.append(ProjCmd({"*": "npx expo start"}, "Start the Expo app", ["run it", "start the app", "run the app on my phone", "start the dev server"], "node"))
    elif "react-native" in deps:
        for os_ in ("android", "ios"):
            p.cmds.append(ProjCmd({"*": f"npx react-native run-{os_}"}, f"Build and run the {os_} app", [f"run on {os_}", f"run the {os_} app"], "node"))
    main = pkg.get("main")
    if main and not scripts.get("start") and os.path.isfile(os.path.join(root, main)):
        p.cmds.append(ProjCmd(_all("node", main), f"Run the package entry point {main}",
                              ["run the program", "start the app", "run it", f"run {main}"], "node"))


def _python(root: str, p: Project, names: list[str]):
    has = {n.lower() for n in names}
    py_files = [n for n in names if n.endswith(".py") and os.path.isfile(os.path.join(root, n))]
    markers = {"pyproject.toml", "requirements.txt", "setup.py", "manage.py", "pipfile", "environment.yml"} & has
    if not markers and not py_files:
        return
    venv = _venv(root)
    active = os.environ.get("VIRTUAL_ENV")
    active_here = bool(active and venv and os.path.normcase(os.path.abspath(active)) ==
                       os.path.normcase(os.path.abspath(os.path.join(root, venv))))
    if venv and not active_here:
        # on Windows, bash (WSL) can't use a Windows venv; on Linux/macOS the venv is bin/python
        py = {"ps": f".\\{venv}\\Scripts\\python", "cmd": f"{venv}\\Scripts\\python",
              "sh": "python3" if os.name == "nt" else f"./{venv}/bin/python"}
        venv_note = f" with the project's {venv} python"
    else:
        py = {"ps": "python", "cmd": "python", "sh": "python3"}
        venv_note = ""

    def P(tail: str, name: str = "", rest: str = "") -> dict:
        return {f: " ".join(x for x in (exe, tail, quote(name, f, path=True) if name else "", rest) if x)
                for f, exe in py.items()}

    reqs = (_read(os.path.join(root, "requirements.txt")) + _read(os.path.join(root, "pyproject.toml"))
            + _read(os.path.join(root, "Pipfile"))).lower()
    p.kinds.append("python")
    fact = "python project"
    if venv:
        fact += f" · {venv}" + (" (active)" if active_here else " (not active)")
    p.facts.append(fact)

    # entry files
    stems = {os.path.splitext(n)[0].lower(): n for n in py_files}
    entries = [stems[s] for s in ENTRY_NAMES if s in stems] or (py_files if len(py_files) == 1 else [])
    for i, f in enumerate(entries[:3]):
        stem = os.path.splitext(f)[0]
        p.cmds.append(ProjCmd(P("", f), f"Run {f}{venv_note}",
                              [f"run {stem}", f"start {stem}", "start python program", "run the program", "run it",
                               "start the app", f"launch {stem}", f"execute {f}"], "python", boost=0.04 if i == 0 else 0))
    if "requirements.txt" in has:
        p.cmds.append(ProjCmd(P("-m pip install -r requirements.txt"), f"Install requirements.txt{venv_note}",
                              ["install dependencies", "install requirements", "pip install requirements",
                               "set up the project", "install packages"], "python"))
    if "pyproject.toml" in has:
        p.cmds.append(ProjCmd(P("-m pip install -e ."), f"Install this project in editable mode{venv_note}",
                              ["install the project", "install it editable", "pip install this package"], "python"))
        m = re.search(r"\[project\.scripts\]\s*\n((?:[^\[\n].*\n?)*)", _read(os.path.join(root, "pyproject.toml")))
        if m:
            for name in re.findall(r"^\s*([\w.-]+)\s*=", m.group(1), re.M)[:4]:
                p.cmds.append(ProjCmd({"*": name}, f"Run this project's `{name}` command (pyproject script)",
                                      [f"run {name}", "run the program", "start the app", "run it"], "python"))
    if not venv and markers:
        p.cmds.append(ProjCmd({"ps": "python -m venv .venv", "cmd": "python -m venv .venv", "sh": "python3 -m venv .venv"},
                              "Create a virtual environment for this project in .venv",
                              ["create a virtual environment", "make a venv", "set up python environment",
                               "isolate dependencies"], "python"))
    if venv and not active_here:
        p.cmds.append(ProjCmd({"ps": f".\\{venv}\\Scripts\\Activate.ps1", "cmd": f"{venv}\\Scripts\\activate.bat",
                               "sh": f"source {venv}/bin/activate"},
                              f"Activate the project's virtual environment ({venv})",
                              ["activate the virtual environment", "activate venv", "use the project environment",
                               "enter the venv", "turn on the environment"], "python", boost=0.05))
    if os.path.isdir(os.path.join(root, "tests")) or any(n.startswith("test_") for n in py_files) or "pytest" in reqs:
        runner = "-m pytest" if "pytest" in reqs else "-m unittest discover"
        p.cmds.append(ProjCmd(P(runner), f"Run the test suite ({runner.split()[1]}){venv_note}",
                              ["run the tests", "test the project", "run unit tests", "check if tests pass"], "python"))
    if "manage.py" in has:
        p.facts[-1] += " · django"
        for sub, txt in (("runserver", "start the server, run the django app, start the dev server, run it"),
                         ("migrate", "apply database migrations, migrate the database"),
                         ("makemigrations", "create migrations for model changes"),
                         ("createsuperuser", "create an admin user"), ("shell", "open the django shell"),
                         ("test", "run the django tests")):
            p.cmds.append(ProjCmd(P(f"manage.py {sub}"), f"Django: manage.py {sub}{venv_note}", [txt, f"django {sub}"],
                                  "python"))
    app = next((stems[s] for s in ("main", "app", "server", "api") if s in stems), None)
    if app and "uvicorn" in reqs or app and "fastapi" in reqs:
        mod = os.path.splitext(app)[0]
        p.cmds.append(ProjCmd(P("-m uvicorn", f"{mod}:app", "--reload"), f"Start the FastAPI/ASGI server from {app} with reload",
                              ["start the server", "run the api", "start the backend", "run it", "start dev server"],
                              "python", boost=0.06))
    if app and "flask" in reqs:
        mod = os.path.splitext(app)[0]
        p.cmds.append(ProjCmd(P("-m flask --app", mod, "run --debug"), f"Start the Flask dev server ({app})",
                              ["start the server", "run the flask app", "run it", "start dev server"], "python", boost=0.06))
    if "streamlit" in reqs:
        target = app or (entries[0] if entries else "app.py")
        p.cmds.append(ProjCmd(P("-m streamlit run", target), f"Start the Streamlit app {target}",
                              ["start the app", "run the dashboard", "run it", "open the streamlit app"], "python",
                              boost=0.06))


def _docker(root: str, p: Project, names: list[str]):
    has = set(names)
    compose = next((n for n in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml") if n in has), None)
    image = re.sub(r"[^a-z0-9_.-]+", "-", os.path.basename(root).lower()).strip("-") or "app"
    if "Dockerfile" in has:
        p.kinds.append("docker")
        p.facts.append("Dockerfile")
        p.cmds.append(ProjCmd({"*": f"docker build -t {image} ."}, f"Build this folder's Dockerfile as image {image}",
                              ["build the docker image", "docker build", "build the container", "containerize it"], "docker"))
        p.cmds.append(ProjCmd({"*": f"docker run --rm -it {image}"}, f"Run the {image} image (build it first)",
                              ["run the container", "docker run", "start the container", "run it in docker"], "docker"))
    if compose:
        text = _read(os.path.join(root, compose))
        services = []
        m = re.search(r"^services:\s*\n((?:[ \t]+.*\n?|\s*\n)*)", text, re.M)
        if m:
            services = re.findall(r"^  ([A-Za-z0-9_.-]+):\s*$", m.group(1), re.M)
        p.kinds.append("compose")
        p.facts.append("compose" + (f": {', '.join(services[:4])}" if services else ""))
        for cmd, cmt, txt, b in (
                ("docker compose up", "Start every compose service in the foreground",
                 "start everything, start the stack, bring it up, run all services, run it", 0.03),
                ("docker compose up -d --build", "Rebuild and start the compose stack in the background",
                 "rebuild and start in background, start detached, up and build", 0),
                ("docker compose down", "Stop and remove the compose stack",
                 "stop everything, shut down the stack, bring it down", 0),
                ("docker compose ps", "Show the compose services and their state",
                 "which services are running, status of containers", 0),
                ("docker compose logs -f", "Follow the logs of every service", "show logs, tail logs, follow logs", 0)):
            p.cmds.append(ProjCmd({"*": cmd}, cmt, txt.split(", ") + [cmd], "compose", boost=b))
        for s in services[:8]:
            p.cmds.append(ProjCmd({"*": f"docker compose logs -f {s}"}, f"Follow the logs of the {s} service",
                                  [f"{s} logs", f"show logs of {s}", f"tail {s}"], "compose"))
            p.cmds.append(ProjCmd({"*": f"docker compose restart {s}"}, f"Restart the {s} service",
                                  [f"restart {s}", f"reboot {s} service"], "compose"))


def _make(root: str, p: Project, names: list[str]):
    for fname, tool in (("Makefile", "make"), ("makefile", "make"), ("justfile", "just")):
        if fname not in names:
            continue
        text = _read(os.path.join(root, fname))
        targets = [t for t in re.findall(r"^([A-Za-z0-9][\w.-]*)\s*:(?!=)", text, re.M) if not t.startswith(".")]
        targets = list(dict.fromkeys(targets))[:15]
        if not targets:
            continue
        p.kinds.append(tool)
        p.facts.append(f"{fname}: {', '.join(targets[:5])}")
        for t in targets:
            hint = SCRIPT_HINTS.get(t, "")
            p.cmds.append(ProjCmd({"*": f"{tool} {t}"}, f"{fname} target \"{t}\"",
                                  [f"run {_words(t)}", _words(t), f"{tool} {t}", hint], tool))


def _others(root: str, p: Project, names: list[str]):
    has = set(names)
    gw = {"ps": ".\\gradlew", "cmd": "gradlew", "sh": "./gradlew"} if "gradlew" in has or "gradlew.bat" in has else None
    table = []
    if "Cargo.toml" in has:
        p.kinds.append("rust"); p.facts.append("rust (cargo)")
        table += [("cargo run", "Build and run the crate", "run it, start the program, run the app"),
                  ("cargo build --release", "Optimized release build", "build the project, compile release"),
                  ("cargo test", "Run the tests", "run the tests, test the project"),
                  ("cargo check", "Type-check quickly without building", "check the code compiles"),
                  ("cargo clippy", "Lint with clippy", "lint the code")]
    if "go.mod" in has:
        p.kinds.append("go"); p.facts.append("go module")
        table += [("go run .", "Run the main package", "run it, start the program, run the app"),
                  ("go build ./...", "Build every package", "build the project, compile"),
                  ("go test ./...", "Run every test", "run the tests, test the project"),
                  ("go mod tidy", "Tidy go.mod/go.sum", "install dependencies, fix modules")]
    if any(n.endswith((".csproj", ".sln", ".fsproj")) for n in names):
        p.kinds.append("dotnet"); p.facts.append(".NET project")
        table += [("dotnet run", "Build and run the project", "run it, start the program, run the app"),
                  ("dotnet build", "Build the project", "build the project, compile"),
                  ("dotnet test", "Run the tests", "run the tests, test the project"),
                  ("dotnet restore", "Restore NuGet packages", "install dependencies, restore packages")]
    if "pom.xml" in has:
        p.kinds.append("maven"); p.facts.append("maven project")
        pom = _read(os.path.join(root, "pom.xml"))
        mvn = {"ps": ".\\mvnw", "cmd": "mvnw", "sh": "./mvnw"} if has & {"mvnw", "mvnw.cmd"} else {"*": "mvn"}
        todo = [("package", "Build the jar", "build the project, compile, package"), ("test", "Run the tests", "run the tests, test the project")]
        todo.append(("quarkus:dev", "Run the Quarkus app with live reload", "run it, start the app, start the server") if "quarkus" in pom else
                    ("spring-boot:run", "Run the Spring Boot app", "run it, start the app, start the server"))
        for sub, cmt, txt in todo:
            p.cmds.append(ProjCmd({f: f"{exe} {sub}" for f, exe in mvn.items()}, cmt, txt.split(", ") + [f"mvn {sub}"], "maven"))
    if gw or "build.gradle" in has or "build.gradle.kts" in has:
        p.kinds.append("gradle"); p.facts.append("gradle project")
        g = gw or {"*": "gradle"}
        for sub, cmt, txt in (("build", "Build with Gradle", "build the project, compile"),
                              ("run", "Run the application", "run it, start the app"),
                              ("test", "Run the tests", "run the tests, test the project")) + ((
                              ("assembleDebug", "Build a debug APK", "build the apk, build the android app"),
                              ("installDebug", "Install the app on the connected device", "install on my phone, run it on the device, run it"))
                              if "com.android.application" in "".join(_read(os.path.join(root, *f.split("/"))) for f in (
                                  "build.gradle", "build.gradle.kts", "app/build.gradle", "app/build.gradle.kts")) else ()):
            p.cmds.append(ProjCmd({f: f"{exe} {sub}" for f, exe in g.items()}, cmt, txt.split(", "), "gradle"))
    if "CMakeLists.txt" in has:
        p.kinds.append("cpp"); p.facts.append("CMake project")
        table += [("cmake -S . -B build", "Configure the CMake build into ./build", "configure the project, cmake configure"),
                  ("cmake --build build", "Build the CMake project", "build the project, compile"),
                  ("ctest --test-dir build", "Run the CMake tests", "run the tests, test the project")]
    if "pubspec.yaml" in has and not re.search(r"^\s+flutter:|^flutter:", _read(os.path.join(root, "pubspec.yaml")), re.M):
        p.kinds.append("dart"); p.facts.append("Dart package")
        table += [("dart run", "Run the package", "run it, start the program, run the app"),
                  ("dart pub get", "Fetch packages", "install dependencies, get packages"),
                  ("dart test", "Run the tests", "run the tests, test the project")]
    elif "pubspec.yaml" in has:
        p.kinds.append("flutter"); p.facts.append("flutter/dart project")
        table += [("flutter run", "Run the Flutter app on a device", "run it, start the app, launch the app"),
                  ("flutter pub get", "Fetch packages", "install dependencies, get packages"),
                  ("flutter test", "Run the tests", "run the tests, test the project"),
                  ("flutter build apk", "Build an Android APK", "build the app, build apk")]
    for cmd, cmt, txt in table:
        p.cmds.append(ProjCmd({"*": cmd}, cmt, txt.split(", ") + [cmd], p.kinds[-1]))
    # loose source files (no build file): tag the folder so that language's recipes rank first
    for exts, kind, label in LOOSE_SOURCES:
        if kind in p.kinds or (kind == "cpp" and "c" in p.kinds):
            continue
        n = sum(1 for x in names if x.lower().endswith(exts))
        if n:
            p.kinds.append(kind); p.facts.append(f"{label} sources ({n})")


LOOSE_SOURCES = [((".cpp", ".cc", ".cxx"), "cpp", "C++"), ((".c",), "c", "C"), ((".go",), "go", "Go"),
                 ((".java",), "java", "Java"), ((".rs",), "rust", "Rust"), ((".kt",), "kotlin", "Kotlin"),
                 ((".rb",), "ruby", "Ruby"), ((".php",), "php", "PHP"), ((".cs",), "dotnet", "C#"),
                 ((".ts",), "typescript", "TypeScript")]


LOOSE_SOURCES += [(g.exts, g.id, g.words.split()[0].capitalize()) for g in stacks.LANGS if g.loose and (g.run or g.binary)]


def _stacks(root: str, p: Project, names: list[str]):
    """Every other kind of project: one row each in stacks.PROJECTS, plus the tasks named in task files."""
    folder = re.sub(r"[^a-z0-9-]+", "-", os.path.basename(root).lower()).strip("-") or "app"
    for kind, label, marks, table in stacks.PROJECTS:
        hit = stacks.matches(root, names, marks)
        if not hit or kind == "rlang" and hit == "DESCRIPTION" and "Package:" not in _read(os.path.join(root, hit), 2000):
            continue
        if kind == "elixir" and "phoenix" in _read(os.path.join(root, hit)):
            label = "Phoenix"
            table = table + [("mix phx.server", "Start the Phoenix server", stacks.SERVE), ("mix ecto.migrate", "Run the database migrations", "migrate the database, run migrations"),
                             ("mix ecto.create", "Create the database", "create the database"), ("mix phx.routes", "List the routes", "show routes, list urls")]
        if kind not in p.kinds:
            p.kinds.append(kind)
        p.facts.append(label)
        for i, (cmd, comment, texts) in enumerate(table):
            cmds = cmd if isinstance(cmd, dict) else {"*": cmd}
            if any("{file}" in c or "{folder}" in c for c in cmds.values()):
                cmds = {f: c.replace("{folder}", folder).replace("{file}", quote(hit, f, path=True)) for f in ("ps", "cmd", "sh") for c in cmds.values()}
            said = [t.strip() for t in texts.split(",")]
            p.cmds.append(ProjCmd(cmds, comment, said + [next(iter(cmds.values())), f"{label} {said[0]}"], kind, boost=0.04))
    for fname in stacks.TASKFILES:
        if fname in names:
            found = stacks.tasks(fname, _read(os.path.join(root, fname)))
            if found:
                p.facts.append(f"{fname}: {', '.join(t for _, t, _ in found[:4])}")
            for cmd, name, body in found:
                p.cmds.append(ProjCmd({"*": cmd}, f"{fname} task \"{name}\"" + (f": {body[:70]}" if body else ""),
                                      [f"run {_words(name)}", _words(name), cmd, SCRIPT_HINTS.get(re.split(r"[:.-]", name)[0], ""), body], "task", boost=0.1))


def _readme(root: str, p: Project, names: list[str]):
    fname = next((n for n in names if n.lower() in ("readme.md", "readme.rst", "readme.txt", "readme")), None)
    if not fname:
        return
    text = _read(os.path.join(root, fname), 120_000)
    heading = ""
    seen = set()
    found = 0
    for m in re.finditer(r"^(#{1,4} [^\n]*)$|^```(\w*)\s*\n(.*?)^```", text, re.M | re.S):
        if m.group(1):
            heading = m.group(1).lstrip("# ").strip()
            continue
        if (m.group(2) or "").lower() not in README_LANGS:
            continue
        for line in m.group(3).splitlines():
            line = re.sub(r"^\s*(?:\$|>|PS [^>]*>|C:\\[^>]*>)\s*", "", line).strip()
            line = re.split(r"\s+(?:#|::)\s", line)[0].strip()
            if not line or len(line) > 140 or line in seen or has_hidden(line):
                continue
            first = re.split(r"\s", line, 1)[0].lower()
            first = first[2:] if first.startswith(".\\") or first.startswith("./") else first
            if first not in README_TOOLS:
                continue
            seen.add(line)
            found += 1
            p.cmds.append(ProjCmd({"*": line}, f"From the README" + (f" ({heading[:50]})" if heading else ""),
                                  [heading, line, f"{heading} {line}"], "readme"))
            if found >= 25:
                return


DETECTORS = (_node, _python, _docker, _make, _others, _stacks, _readme)


def scan(root: str) -> Project:
    p = Project(root)
    try:
        names = os.listdir(root)
    except OSError:
        return p
    for det in DETECTORS:
        try:
            if det is _node:
                if "package.json" in names:
                    det(root, p)
            else:
                det(root, p, names)
        except Exception:
            log.exception("%s skipped", det.__name__)
    for c in p.cmds:
        c.comment = printable(c.comment)
    p.facts = [printable(f) for f in p.facts]
    return p


# ------------------------------------------------------------------ cached, searchable

class ProjectContext:
    """Scans the current folder (cached until something in it changes) and searches its commands."""

    def __init__(self, retriever):
        self.retriever = retriever
        self._cache: dict[str, tuple] = {}
        self._lock = threading.Lock()
        self._embedding = threading.Lock()

    def _stamp(self, root: str):
        try:
            st = [os.stat(root).st_mtime]
            for n in MARKERS:
                fp = os.path.join(root, n)
                if os.path.exists(fp):
                    st.append((n, os.stat(fp).st_mtime))
            return tuple(st)
        except OSError:
            return None

    def project(self, cwd: str):
        """-> (Project, Index-or-None)."""
        root = os.path.abspath(cwd)
        stamp = self._stamp(root)
        with self._lock:
            hit = self._cache.get(root)
            if hit and hit[0] == stamp:
                return hit[1], hit[2], hit[3]
        proj = scan(root)
        idx, owners = None, []
        if proj.cmds:
            from .retriever import Index
            texts = []
            for i, c in enumerate(proj.cmds):
                for t in c.texts + [c.comment]:
                    if t and t.strip():
                        texts.append(t)
                        owners.append(i)
            idx = Index(texts, owners, [1.0] * len(texts))
        with self._lock:
            self._cache[root] = (stamp, proj, idx, False)
            if len(self._cache) > 64:
                self._cache.pop(next(iter(self._cache)))
        return proj, idx, False

    def _ensure_dense(self, root: str, idx):
        if idx is None or idx.dense is not None or self.retriever.dense_status != "ready":
            return
        try:
            with self._embedding:  # if warm() is already on it, wait for that instead of doing it twice
                if idx.dense is None:
                    idx.dense = self.retriever.embedder.encode(idx.texts)
        except Exception:
            log.exception("project embeddings skipped")
            idx.dense = None

    def warm(self, cwd: str):
        """Read and index this folder in the background, so the first suggestion doesn't have to."""
        def run():
            try:
                self._ensure_dense(os.path.abspath(cwd), self.project(cwd)[1])
            except Exception:
                log.exception("folder not indexed ahead of time")
        threading.Thread(target=run, daemon=True, name="jinni-warm").start()

    def search(self, query: str, flavor: str, cwd: str, min_score: float = 0.3, qvec=None):
        """-> [(ProjCmd, command, score)] best first."""
        proj, idx, _ = self.project(cwd)
        if idx is None:
            return []
        self._ensure_dense(proj.root, idx)
        s = idx.owner_scores(query, qvec if idx.dense is not None else None)
        out = []
        for i in sorted(range(len(proj.cmds)), key=lambda i: -s[i]):
            if s[i] < min_score:
                break
            c = proj.cmds[i]
            cmd = c.command(flavor)
            if cmd:
                out.append((c, cmd, float(s[i])))
        return out
