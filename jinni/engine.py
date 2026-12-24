"""Query -> ranked, slot-filled command candidates."""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field

from .danger import DANGER_RE, is_dangerous, sounds_dangerous
from .library import acts
from .kb import Entry, by_id
from .retriever import Retriever, normalize
from .store import log
from .stacks import LANGS, ext_tools
from .slots import RUNNER_EXT, STOPWORDS, extract, fill, render, retrieval_text, Extraction

# words that carry no "which thing" information when comparing two requests
_FILLER = {normalize(w) for w in STOPWORDS | {"check", "whats", "what's", "tell", "know", "see", "run", "do", "go",
                                             "quick", "quickly", "again", "real", "actually", "installed"}}


def content_tokens(text: str) -> list[tuple[str, str]]:
    """[(normalized, surface)] for the meaningful words of a request."""
    out = []
    for w in re.findall(r"[A-Za-z0-9+#._\-]+", text):
        n = normalize(w)
        if n and n not in _FILLER:
            out.append((n, w))
    return out


_VOCAB: dict[str, set] = {}


def entry_words(e: Entry) -> set:
    v = _VOCAB.get(e.id)
    if v is None:
        from .kb import PLACEHOLDER_RE
        text = " ".join(e.intents) + " " + e.comment + " " + e.id.replace("_", " ") + " " + \
            " ".join(PLACEHOLDER_RE.sub(" ", c) for c in e.cmds.values())
        v = set(normalize(text).split())
        _VOCAB[e.id] = v
    return v


def adapt_memory(old_query: str, new_query: str, command: str, comment: str):
    """Analogy over your own history.

    If the new request differs from a remembered one by exactly one word, and that word appears in the remembered
    command, swap it: ("check python version" -> python --version) + "check docker version" -> docker --version.
    Returns (command, comment, penalty); command is None when the memory doesn't transfer.
    """
    old, new = content_tokens(old_query), content_tokens(new_query)
    on, nn = {n for n, _ in old}, {n for n, _ in new}
    gone, added = on - nn, nn - on
    if not gone and not added:
        return command, comment, 0.0
    if len(gone) == 1 and len(added) == 1:
        g, a = next(iter(gone)), next(iter(added))
        g_surf = next(w for n, w in old if n == g)
        a_surf = next(w for n, w in new if n == a)
        pat = re.compile(r"(?<![\w])" + re.escape(g_surf) + r"(?![\w])", re.I)
        if pat.search(command):
            return pat.sub(lambda m: a_surf, command), pat.sub(lambda m: a_surf, comment or ""), 0.04
        return None, None, 0.0
    # differs in several meaningful words: only keep it if the command doesn't depend on the words that changed
    pen = 0.0
    for g in gone:
        surf = next(w for n, w in old if n == g)
        pen += 0.3 if re.search(r"(?<![\w])" + re.escape(surf) + r"(?![\w])", command, re.I) else 0.08
    pen += 0.22 * len(added)
    return command, comment, pen

DESTRUCTIVE_WORDS = re.compile(
    r"\b(delete|remove|rm|del|erase|wipe|clean|clear|kill|stop|end|terminate|force|shut|shutdown|restart|reboot|"
    r"reset|discard|throw|uninstall|prune|purge|empty(?!\s+(?:files?|folders?|dirs?|directories|lines?)\b)|drop|undo|revert|free|get rid|nuke|destroy|close|abort)\b", re.I)

# file extension in the query -> tool that a matching recipe would use
EXT_TOOL = {"py": "python|pytest|pyinstaller|black|ruff", "js": "node", "mjs": "node", "ts": "tsx|tsc|ts-node",
            "ps1": "powershell", "sh": "bash",
            "go": r"^go\s|gofmt", "java": r"javac?\s|mvn|gradle", "jar": r"java -jar", "rs": "rustc|cargo",
            "cpp": r"g\+\+|clang\+\+|cmake", "c": r"^gcc|^clang\s", "kt": "kotlin", "rb": "ruby|gem|bundle",
            "php": "php|composer", "cs": "dotnet|csc",
            "ipynb": "jupyter", "zip": "Archive|tar|zip", "gz": "tar", "tgz": "tar", "json": "json", "csv": "Csv|column",
            **ext_tools()}

KIND_PREFIX = {"python": ("pip_", "py_", "venv", "pytest"), "node": ("npm_", "node_", "npx"),
               "docker": ("docker_",), "compose": ("compose_", "docker_"), "rust": ("cargo", "rust_"), "go": ("go_",),
               "dotnet": ("dotnet",), "make": ("make",), "flutter": ("flutter",),
               "cpp": ("cpp_", "cmake"), "c": ("c_",), "java": ("java_",), "maven": ("mvn_", "java_"),
               "gradle": ("gradle_", "java_"), "kotlin": ("kotlin_",), "ruby": ("ruby_",), "php": ("php_",),
               "typescript": ("ts_",), **{g.id: (g.id + "_",) for g in LANGS}}

LANG_OF = {**{x.lstrip("."): g.words.split()[0] for g in LANGS for x in g.exts},
           "rs": "rust", "ts": "typescript", "go": "go", "java": "java", "py": "python", "c": "c", "cpp": "c++", "cc": "c++", "kt": "kotlin",
           "rb": "ruby", "php": "php", "js": "node"}

_UNIX_HEADS: set | None = None


def unix_heads() -> set:
    """First words of bash recipes that read differently in PowerShell / cmd (grep, which, cat, rm, ...)."""
    global _UNIX_HEADS
    if _UNIX_HEADS is None:
        from .kb import ENTRIES
        _UNIX_HEADS = set()
        for e in ENTRIES:
            sh_t, ps_t = e.cmds.get("sh", ""), e.cmds.get("ps", "")
            m = re.match(r"([a-z][\w+-]*)\b", sh_t)
            if m and ps_t and not ps_t.startswith(m.group(1)):
                _UNIX_HEADS.add(m.group(1))
    return _UNIX_HEADS


# words that say what to do but not to what: "run", "build it", "test this program"
VAGUE = set(normalize("run runs start build compile test tests debug clean format lint check program project app code "
                      "serve server dev everything thing").split())

KIND_WORD = {"cpp": "c++", "c": "c program", "node": "node", "python": "python", "typescript": "typescript",
             "maven": "maven", "gradle": "gradle", "dotnet": "dotnet", "compose": "docker compose",
             **{g.id: g.words.split()[0] for g in LANGS}}

# toolchain commands that only work inside a project of that kind (go run . needs go.mod, ...)
NEEDS_PROJECT = [(re.compile(r"^go_(?:run|build|test|cover|tidy|vet|fmt|cross)$"), ("go.mod",)),
                 (re.compile(r"^cargo_(?!new)"), ("Cargo.toml",)),
                 (re.compile(r"^mvn_(?!new)"), ("pom.xml",)),
                 (re.compile(r"^gradle_(?!init)"), ("build.gradle", "build.gradle.kts", "settings.gradle")),
                 (re.compile(r"^dotnet_(?:run|build|test|add)$"), (".csproj", ".sln", ".fsproj")),
                 (re.compile(r"^(?:npm_test|npm_run)$"), ("package.json",)),
                 (re.compile(r"^cmake_build$"), ("CMakeLists.txt",)), (re.compile(r"^make_run$"), ("Makefile", "makefile"))]


ALL_RUNNER_EXTS = {x for _, v in RUNNER_EXT for x in (v if isinstance(v, tuple) else (v,))} - {".exe"}
KNOWN_PY = set("""requests numpy pandas flask django fastapi uvicorn pytest matplotlib scipy scikit-learn sklearn torch
tensorflow keras transformers pillow opencv-python beautifulsoup4 bs4 selenium sqlalchemy pydantic black ruff mypy
jupyter notebook streamlit gradio httpx aiohttp boto3 openai anthropic langchain rich typer click tqdm pyyaml
python-dotenv celery redis psycopg2 pymongo seaborn plotly pyinstaller poetry""".split())
KNOWN_NPM = set("""express react react-dom vue svelte next nuxt vite typescript tsx ts-node axios lodash dayjs moment
jest vitest mocha chai eslint prettier nodemon dotenv cors mongoose prisma zod socket.io tailwindcss postcss
webpack esbuild rollup @types/node three d3 chart.js jquery bootstrap sass""".split())
VERSION_ASK = re.compile(r"\bversions?\b|--version\b", re.I)
INSTALL_VERB = re.compile(r"\b(install|set\s*up|setup|get|download|add)\b", re.I)
NEW_VERB = re.compile(r"\b(?:new|create|start|make|scaffold|init|initiali[sz]e|generate|set\s*up|bootstrap|begin)\b", re.I)
CREATE_VERB = re.compile(r"\b(?:make|create|new|touch|write)\b(?:\s+(?:a|an|the|new|empty|blank|source|code))*"
                         r"\s+(?:files?\b|[\w.\-]+\.[A-Za-z]{1,5}\b)(?!.*\bfrom\b)", re.I)
RUN_VERB = re.compile(r"\b(run|execute|exec|compile|build|start|launch|debug|test)\b", re.I)
# recipes that change files: only an answer when you used their verb
_V = lambda rx: re.compile(rx, re.I)  # noqa: E731
VERB_REQUIRED = {
    "replace_text": _V(r"\b(replace|substitut\w*|swap|change)\b"), "replace_ext": _V(r"\b(replace|substitut\w*|swap|change)\b"),
    "write_text": _V(r"\b(write|put|save|echo|overwrite|set|with|containing|says?|saying)\b"),
    "append_text": _V(r"\b(append|add|put|write|echo)\b"),
    "rename": _V(r"\b(rename|name|call)\b"), "rename_ext": _V(r"\b(rename|change|switch|extensions?)\b"),
    "mv": _V(r"\b(move|mv|put|relocate|transfer)\b"), "mv_ext": _V(r"\b(move|mv|put|relocate|transfer)\b"),
    "cp": _V(r"\b(copy|cp|duplicate|clone|back\s?up|backup)\b"), "cp_dir": _V(r"\b(copy|cp|duplicate|clone|back\s?up|backup)\b"),
    "mkdir": _V(r"\b(make|create|new|mkdir|md|add|folder called|folder named)\b"),
    "open_url": _V(r"\b(open|go|goto|visit|browse|launch|start|show me)\b"),
    "wifi_on": _V(r"\b(on|enable|turn|switch)\b"), "wifi_off": _V(r"\b(off|disable|turn|switch)\b"),
}
CONVERTS = {
    "media_convert": set("mp3 mp4 gif wav webm mkv avi mov m4a ogg flac aac".split()),
    "image_convert": set("png jpg jpeg webp gif bmp ico tif tiff avif heic pdf".split()),
    "doc_convert": set("md docx html pdf epub odt rst tex latex pptx".split()),
}
STRONG_VERBS = re.compile(r"\b(kill|delete|remove|rm|del|erase|wipe|uninstall|terminate|nuke|destroy|purge)\b", re.I)
ENDS = re.compile(r"\b(?:(?:kill|delet|remov|eras|wip|uninstall|terminat|nuk|destroy|purg|prun|clean|clear|empt|stop|quit|exit|drop|discard|"
                  r"reset|shut|halt|cancel|abort|truncat|forget|revok|unlink|leav|disabl|detach|undeploy)\w*|rm|del|down|end)\b", re.I)
INSTALLERS = {"pip_install", "npm_add", "npm_add_dev", "app_install", "cargo_add", "dotnet_add", "go_get", "go_install"}
UNINSTALL_VERB = re.compile(r"\b(uninstall|remove|delete|get\s+rid\s+of)\b", re.I)
# commands that are also plain English verbs: "make a folder" is not GNU make
ENGLISH_CMDS = {"make", "open", "start", "sleep", "wait", "time", "watch", "test", "echo", "set", "show", "get", "go",
                "run", "find", "copy", "move", "list", "type", "print", "kill", "stop", "help", "clear", "sort", "head",
                "tail", "more", "less", "free", "top", "file", "diff", "date", "who", "last", "install", "update",
                "for", "source", "export", "cut", "column", "time", "sudo"}
# below this the best guess is a guess: show nothing (or let the local model try) instead of a wrong command
MIN_CONFIDENCE = 0.3
LIB_BIAS = -0.02   # the library is broad and untested: at equal match, a recipe of our own wins
# deleting these is never what anybody meant
ROOT_TARGET = re.compile(r"^(?:/|/\*|~|~/|\*|[A-Za-z]:\\?|[A-Za-z]:\\\*|\$HOME|%USERPROFILE%|C:\\Windows.*|/usr|/etc|/bin)$", re.I)


def runner_exts(tmpl: str) -> tuple[str, ...]:
    """Which file types a run/compile recipe works on: 'go run {{file}}' -> ('.go',)."""
    for rx, x in RUNNER_EXT:
        if re.search(rx, tmpl.strip(), re.I):
            return x if isinstance(x, tuple) else (x,)
    return ()


def _has_project_file(cwd: str, wanted: tuple[str, ...]) -> bool:
    try:
        names = os.listdir(cwd)
    except OSError:
        return True
    return any(n in wanted or (w.startswith(".") and n.endswith(w)) for n in names for w in wanted)


TYPE_EVIDENCE = {  # slot type -> extraction field that is evidence for it
    "size": "sizes", "ext": "exts", "port": "ports", "url": "urls", "host": "hosts", "days": "days", "secs": "secs",
    "file": "files", "path": "paths",
}


@dataclass
class Candidate:
    command: str
    comment: str
    source: str = "kb"          # kb | lib | memory | project | ai
    score: float = 0.0
    entry_id: str = ""
    danger: bool = False
    missing: list[str] = field(default_factory=list)
    unexplained: int = 0        # meaningful words of the request this recipe doesn't account for


class Engine:
    def __init__(self, retriever: Retriever, context=None, available=None, library=None):
        self.retriever = retriever
        self.library = library            # Library: documented examples for everything the recipes don't cover
        self.context = context            # ProjectContext: commands that come from the current folder
        self.available = available        # word -> bool: is this program installed?

    def suggest(self, query: str, flavor: str, cwd: str | None = None, k: int = 7) -> tuple[list[Candidate], Extraction]:
        """Understand the request (filler, typos), rank recipes, and only answer when reasonably sure."""
        from .understand import spell, strip_filler
        cwd = cwd or os.getcwd()
        clean = strip_filler(query)
        out, ex = self._suggest(clean, flavor, cwd, k)
        fixed, changes = spell(clean, cwd)
        if changes:  # try the corrected spelling too; keep it only if it is clearly the better reading
            out2, ex2 = self._suggest(fixed, flavor, cwd, k)
            # a correction may only fix words that choose the command, never a value ("switch to mian" stays mian)
            top_e = by_id(out2[0].entry_id) if out2 and out2[0].entry_id else None
            words = entry_words(top_e) if top_e is not None else set()
            if out2 and out2[0].source == "lib":
                words = set(normalize(out2[0].comment + " " + out2[0].command.split()[0]).split())
            if words:
                bad = [(a, b) for a, b in changes if normalize(b) not in words]
                if bad:
                    changes = [c for c in changes if c not in bad]
                    fixed = clean
                    for a, b in changes:
                        fixed = re.sub(r"\b" + re.escape(a) + r"\b", b, fixed, count=1)
                    out2, ex2 = self._suggest(fixed, flavor, cwd, k) if changes else ([], ex)
            # "kil python": once corrected it asks to kill something, so that reading wins even at a slightly lower score
            margin = -0.15 if any(STRONG_VERBS.fullmatch(b) for _, b in changes) else 0.05
            if out2 and (not out or out2[0].score > out[0].score + margin):
                note = "  (read " + ", ".join(f"\"{a}\" as \"{b}\"" for a, b in changes) + ")"
                out = [Candidate(c.command, c.comment + note, c.source, c.score, c.entry_id, c.danger, c.missing)
                       if i == 0 else c for i, c in enumerate(out2)]
                ex = ex2
        # you named the tool, so even a loose match is about the right thing
        enough = MIN_CONFIDENCE - 0.08 if out and out[0].source == "lib" and out[0].command.split()[0].lower() in query.lower().split() else MIN_CONFIDENCE
        while len(out) > 1 and out[0].unexplained and out[0].source in ("kb", "lib") and out[0].score < 0.5:
            out = out[1:]   # it explains nothing you said; maybe the next one does
        if out and (out[0].score < enough or
                    (out[0].unexplained and out[0].source in ("kb", "lib") and out[0].score < 0.5)):
            out = []  # a guess that explains none of what you said is not an answer
        return out, ex

    def _suggest(self, query: str, flavor: str, cwd: str, k: int) -> tuple[list[Candidate], Extraction]:
        ex = extract(query, cwd)
        rq = retrieval_text(ex)
        hits = self.retriever.search_kb(query, alt=rq, k=60)
        evidence = ex.evidence()
        destructive_ask = bool(DESTRUCTIVE_WORDS.search(query))
        installs = bool(re.match(r"\W*(?:please\s+)?install\b", query, re.I))
        strong_verbs = {normalize(w) for w in STRONG_VERBS.findall(query)}
        in_git = _in_git(cwd)
        file_exts = {f.rsplit(".", 1)[-1].lower() for f in ex.files if "." in f} | {x.lower() for x in ex.exts}
        q_content = list(dict.fromkeys(n for n, _ in content_tokens(query)))
        kinds, pm = set(), ""
        if self.context is not None:
            try:
                proj = self.context.project(cwd)[0]
                kinds, pm = set(proj.kinds), proj.pm
            except Exception:
                log.exception("folder scan skipped")

        # "make / create / new file X" without run/compile words: you want the file itself
        create_ask = bool(CREATE_VERB.search(query)) and not RUN_VERB.search(query)
        try:  # source files lying in this folder (hello.cpp, Main.java, ...)
            here_exts = {os.path.splitext(n)[1].lower() for n in os.listdir(cwd)} & ALL_RUNNER_EXTS
        except OSError:
            here_exts = set()
        # a vague request ("run", "build it") in a project: read it as being about this folder's language
        if kinds and set(normalize(query).split()) & VAGUE and len(q_content) <= 3 and all(n in VAGUE for n in q_content):
            seen = {e.id: i for i, (e, _) in enumerate(hits)}
            for kind in sorted(kinds & KIND_PREFIX.keys())[:2]:
                word = KIND_WORD.get(kind, kind)
                for e, sim in self.retriever.search_kb(f"{query} {word}", k=8):
                    sim -= 0.04  # a reading, not what was typed
                    if e.id in seen:
                        i = seen[e.id]
                        if sim > hits[i][1]:
                            hits[i] = (e, sim)
                    else:
                        seen[e.id] = len(hits)
                        hits.append((e, sim))
        # "run fib.jl": the file says which language, so look at that language's recipes too
        for fx in sorted(file_exts & LANG_OF.keys())[:2]:
            seen = {e.id: i for i, (e, _) in enumerate(hits)}
            about = re.sub(r"\S+\." + re.escape(fx) + r"\b", "file", query, flags=re.I)
            for e, sim in self.retriever.search_kb(f"{about} {LANG_OF[fx]}", k=6):
                if e.id not in seen:
                    hits.append((e, sim - 0.04))
                elif sim - 0.04 > hits[seen[e.id]][1]:
                    hits[seen[e.id]] = (e, sim - 0.04)
        # "grep foo app.py", "which python": you typed the bash command you know - translate it
        first_word = (re.match(r"\s*([a-z][\w+-]*)", query.lower()) or [None, ""])[1]
        toks = query.split()
        commandish = len(toks) <= 3 or bool(re.search(r"(?:^|\s)--?\w|[|<>]", query)) or bool(ex.files)
        unix_cmd = first_word if (commandish and flavor != "sh" and first_word in unix_heads()
                                  and first_word not in ENGLISH_CMDS) else ""
        cands: list[Candidate] = []
        for e, sim in hits:
            tmpl = e.template(flavor)
            if not tmpl:
                continue
            f = fill(e, flavor, ex, cwd)
            slots = e.slots(flavor)
            if e.id in CONVERTS and (f.values.get("ext") or "").lower() not in CONVERTS[e.id] and f.values.get("ext"):
                continue  # ffmpeg doesn't write PDFs
            if e.id == "doc_convert" and file_exts & (CONVERTS["image_convert"] | CONVERTS["media_convert"]) - {"pdf"}:
                continue  # nor does pandoc read pictures
            types = {e.slot_info(s)[0] for s in slots}
            score = sim
            required = [s for s in slots if e.slot_info(s)[1] is None]
            score += 0.05 * len([s for s in required if s in f.from_query])
            score -= 0.09 * len(f.missing)
            score += 0.06 * len(f.rx_hits & set(slots))  # entry-specific pattern matched the query
            # typed evidence in the query that this entry can / cannot consume
            lang_match = any(EXT_TOOL.get(fx) and re.search(EXT_TOOL[fx], tmpl, re.I) for fx in file_exts)
            for typ, fld in TYPE_EVIDENCE.items():
                if fld in evidence:
                    if typ in types and any(e.slot_info(s)[0] == typ and s in f.from_query for s in slots):
                        score += 0.07 if typ not in ("path", "file") else 0.03
                    elif fld in ("sizes", "exts", "ports", "urls", "days") and not (fld == "exts" and lang_match):
                        score -= 0.05
            # context: git recipes only make sense inside a repository
            if e.tags == "git" and not in_git and e.id not in ("git_init", "git_clone", "git_config"):
                score -= 0.15
            # the file type in the query matches the tool this recipe uses (script.py -> python)
            for fx in file_exts:
                tool = EXT_TOOL.get(fx)
                if tool and re.search(tool, tmpl, re.I):
                    score += 0.08
            # the file you named decides the language: "run main.rs" is rustc, never go/gcc/Invoke-Item
            rx_exts = runner_exts(tmpl)
            named = {"." + f.rsplit(".", 1)[-1].lower() for f in ex.files if "." in f}
            if named:
                if rx_exts and named & set(rx_exts):
                    score += 0.15 if not create_ask else -0.3  # "make file ammar.cpp" creates it, doesn't compile it
                elif rx_exts:
                    score -= 0.3
                if (e.id in ("open_file", "edit", "code", "cat", "start") and named & ALL_RUNNER_EXTS
                        and RUN_VERB.search(query)):
                    score -= 0.25  # "run main.rs" means run it, not open it
            # a compile/run recipe with no file to work on loses to one whose file is right here
            if rx_exts and "file" in f.missing and here_exts - set(rx_exts):
                score -= 0.1
            # "install X": which package manager? the folder's files and well-known package names decide
            if e.id in ("pip_install", "npm_add", "npm_add_dev", "app_install") and INSTALL_VERB.search(query):
                pkgs = {v.lower() for v in str(f.values.get("pkg") or "").split()}
                if e.id == "pip_install" and (pkgs & KNOWN_PY or ".py" in here_exts):
                    score += 0.15
                elif e.id == "npm_add" and (pkgs & KNOWN_NPM or here_exts & {".js", ".ts"}):
                    score += 0.15
                elif e.id == "app_install" and pkgs & (KNOWN_PY | KNOWN_NPM):
                    score -= 0.15
                elif e.id in ("npm_add", "npm_add_dev") and pkgs & KNOWN_PY and not pkgs & KNOWN_NPM:
                    score -= 0.2  # numpy is not an npm package
                elif e.id == "pip_install" and pkgs & KNOWN_NPM and not pkgs & KNOWN_PY:
                    score -= 0.2
            if e.id in ("pip_uninstall", "npm_remove", "app_uninstall") and UNINSTALL_VERB.search(query):
                pkgs = {v.lower() for v in str(f.values.get("pkg") or "").split()}
                if e.id == "pip_uninstall" and (pkgs & KNOWN_PY or ".py" in here_exts):
                    score += 0.2
                elif e.id == "npm_remove" and (pkgs & KNOWN_NPM or here_exts & {".js", ".ts"}):
                    score += 0.2
                elif e.id == "app_uninstall" and pkgs & (KNOWN_PY | KNOWN_NPM):
                    score -= 0.2
            if first_word and flavor != "sh" and len(first_word) > 1 and first_word not in ENGLISH_CMDS:
                sh_t = e.cmds.get("sh", "")
                if sh_t and re.match(re.escape(first_word) + r"\b", sh_t) and not re.match(re.escape(first_word) + r"\b", tmpl):
                    score += 0.3 if commandish else 0.1
            if unix_cmd and not re.match(re.escape(unix_cmd) + r"\b", e.cmds.get("sh", "")):
                score -= 0.2  # you typed `which ...`: only translations of `which` are the answer
            # "cd ." goes nowhere: "open this folder" means show it, not move into it
            if e.id in ("cd", "mkdir_cd") and str(f.values.get("path") or f.values.get("target") or "") in (".", "./", ".\\"):
                score -= 0.5
            # asking for a version: commands that don't print one are wrong answers
            if VERSION_ASK.search(query) and not re.search(r"version|-v\b|\bver\b", tmpl + " " + e.comment, re.I):
                score -= 0.25
            # installing is only what you meant if you said install / set up / get / add
            if (e.id.startswith("install_") or e.id in INSTALLERS) and not INSTALL_VERB.search(query):
                score -= 0.3
            if e.id in ("pip_uninstall", "npm_remove", "app_uninstall") and not UNINSTALL_VERB.search(query) or \
                    e.id == "pip_upgrade" and not re.search(r"\b(?:up(?:grade|date)|latest|newest)\b", query, re.I):
                score -= 0.3
            # printing a version or opening a prompt is only an answer to asking for that
            if e.id.endswith("_ver") and not re.search(r"\b(?:versions?|installed|check|which|have)\b|--?v", query, re.I) or \
                    e.id.endswith("_repl") and not re.search(r"\b(?:repl|shell|prompt|console|interactive\w*|open|start|launch|enter|connect)\b", query, re.I) \
                    and len(query.split()) > 1:
                score -= 0.3
            # and so is starting a project
            if e.tags.startswith("new ") and not NEW_VERB.search(query):
                score -= 0.35
            # project-only toolchain commands are a bad bet outside such a project
            for need_rx, wanted in NEEDS_PROJECT:
                if need_rx.match(e.id) and cwd and not _has_project_file(cwd, wanted):
                    score -= 0.12
                    break
            # "kill python" / "delete notes.txt": a harmless recipe that ignores the verb is the wrong one
            if strong_verbs and not e.danger and not (strong_verbs & entry_words(e)):
                score -= 0.35
            if installs and "install" not in entry_words(e) and "install" not in tmpl:
                score -= 0.2      # "install requests" is about a package, not about sending requests
            # never offer destructive recipes unless the user asked for something destructive
            if e.danger and not destructive_ask:
                score -= 0.3
            # the folder you're in disambiguates: "install requests" means pip in a python project
            if kinds and any(e.id.startswith(pfx) for k in kinds for pfx in KIND_PREFIX.get(k, ())):
                score += 0.1
            # coverage: every meaningful word you typed should be explained by the recipe or end up in a slot
            filled = " ".join(normalize(str(f.values[x])) for x in f.from_query if f.values.get(x))
            vocab = entry_words(e)
            unexplained = [n for n in q_content if n not in vocab and n not in filled
                           and not (e.danger and DESTRUCTIVE_WORDS.fullmatch(n))]
            score -= 0.11 * min(2, len(unexplained)) + (0.15 if unexplained and e.tags.startswith("new ") else 0)
            # optional slots that got real values from the query
            score += 0.02 * len([s for s in slots if s not in required and s in f.from_query])
            cmd, comment = render(e, flavor, f)
            if e.danger and any(ROOT_TARGET.match(str(f.values.get(x) or "").strip()) for x in ("target", "path", "file")):
                continue  # never offer to wipe a drive, your home folder or the system
            if pm and pm != "npm" and cmd.startswith("npm "):  # speak the project's package manager
                cmd = re.sub(r"^npm install (?=\S)", f"{pm} add ", cmd)
                cmd = re.sub(r"^npm ", pm + " ", cmd)
                comment = comment.replace("npm", pm)
            # environment: a recipe whose program isn't installed here is a worse bet
            if self.available and flavor != "sh":
                first = re.split(r"\s", cmd.strip(), 1)[0]
                if re.fullmatch(r"[A-Za-z][\w.+]*", first) and not self.available(first):
                    score -= 0.15
                    comment += f"  ({first} isn't installed)"
            std = re.search(r"\bc\+\+\s?(11|14|17|20|23|2b|2c)\b", query, re.I)
            if std and "-std=c++17" in cmd:  # "compile with c++20"
                cmd = cmd.replace("-std=c++17", f"-std=c++{std.group(1)}")
            need = VERB_REQUIRED.get(e.id)
            if e.id == "rename_ext" and not need.search(query):
                continue  # "convert logo.png to pdf": a new name doesn't make it a PDF
            if need is not None and not need.search(query):
                score -= 0.3  # rewriting / renaming / moving files only answers a request to do that
            danger = e.danger or is_dangerous(cmd, cwd)
            if e.id == "write_text" and f.values.get("file") and cwd and os.path.isfile(os.path.join(cwd, str(f.values["file"]))):
                danger = True  # overwriting a file that exists: ask twice
                comment += "  (it exists - this replaces its contents!)"
            if e.id == "touch" and f.values.get("file") and cwd and os.path.exists(os.path.join(cwd, str(f.values["file"]))):
                comment += "  (it already exists)"
            cands.append(Candidate(cmd, comment, "kb", score, e.id, danger, f.missing,
                                   len(unexplained) if q_content and len(unexplained) == len(q_content) else 0))

        # personal memory (exact past choices for similar requests)
        here = os.path.normcase(os.path.abspath(cwd)) if cwd else None
        for it, sim in self.retriever.search_memory(query, flavor, min_score=0.45):
            command, comment, pen = adapt_memory(it["query"], query, it["command"], it.get("comment") or "")
            if command is None:
                continue
            adapted = command != it["command"]
            boost = 0.15 + 0.03 * min(5, it.get("count", 1)) - pen
            dirs = it.get("dirs") or {}
            if here and dirs:  # "run it" means different things in different projects
                boost += 0.12 if here in dirs else -0.04
            if it.get("taught"):
                boost += 0.1
            if adapted:
                comment = (comment or f"like what you ran for \"{it['query']}\"")
            cands.append(Candidate(command, comment or "you ran this before for: " + it["query"],
                                   "memory", sim + boost, "", is_dangerous(command, cwd), []))

        # the folder you're in: package.json scripts, venv python, compose services, README commands...
        if self.context is not None:
            try:
                qv = self.retriever.qvec(query)
                for pc, cmd, sim in self.context.search(query, flavor, cwd, qvec=qv)[:6]:
                    words = set(normalize(" ".join(pc.texts + [pc.comment, cmd])).split())
                    unexplained = [n for n in q_content if n not in words]
                    sim -= 0.18 * min(2, len(unexplained))  # fixed commands: an unexplained word means you want something else
                    if destructive_ask and not DANGER_RE.search(cmd):
                        sim -= 0.4  # "kill python" is not a request to run your script
                    if pc.kind == "readme":  # "install requests" is not the README's "Install" section
                        said = {n for n, _ in content_tokens(" ".join(pc.texts + [cmd]))}
                        sim -= 0.35 * (sum(n not in said for n in q_content) / len(q_content) if q_content else 0)
                        if installs and unexplained:
                            sim -= 0.25   # you named a package, and the README's line installs something else
                    if unix_cmd and not cmd.startswith(unix_cmd):
                        sim -= 0.2  # "which python" asks about python, it doesn't run your script
                    score = sim + 0.12 + pc.boost
                    if q_content and not unexplained and pc.kind != "readme":
                        # "build it" fits both `go build .` and this project's `go build ./...`: the project's own wins
                        tool = cmd.split()[0]
                        rival = max((c.score for c in cands if c.source == "kb" and not c.missing
                                     and c.command.split()[:1] == [tool]), default=0.0)
                        if score < rival <= score + 0.15:
                            score = rival + 0.01
                    cands.append(Candidate(cmd, pc.comment, "project", score, "",
                                           is_dangerous(cmd, cwd), []))
            except Exception:
                log.exception("project commands skipped")

        if self.library is not None:
            try:
                cands += self._from_library(query, ex, flavor, cwd, cands, destructive_ask, q_content)
            except Exception:
                log.exception("command library skipped")

        # dedupe by command, keep best
        best: dict[str, Candidate] = {}
        for c in cands:
            key = c.command.strip()
            prev = best.get(key)
            if prev is None:
                best[key] = c
                continue
            keep, other = (c, prev) if c.score > prev.score else (prev, c)
            # the folder's own description ("package.json script dev: vite") beats a generic recipe comment
            if other.source == "project" and keep.source != "project":
                keep = Candidate(keep.command, other.comment, "project", keep.score, keep.entry_id, keep.danger,
                                 keep.missing)
            best[key] = keep
        out = sorted(best.values(), key=lambda c: -c.score)
        kb_scores = [c.score for c in out if c.source == "kb"]  # floor is relative to the best recipe
        if kb_scores:  # drop recipes that are clearly unrelated to the best recipe (memory hits always stay)
            floor = max(0.12, kb_scores[0] - 0.6)
            out = [c for c in out if c.source != "kb" or c.score >= floor] or out[:1]
        return out[:k], ex


    def _from_library(self, query, ex, flavor, cwd, cands, destructive_ask, q_content) -> list[Candidate]:
        """Documented examples, ranked behind a recipe of Jinni's own that already answers the request."""
        from .platforms import PLATFORM
        lib = self.library
        lib.load()
        installed = self.available if self.available and (flavor != "sh" or os.name != "nt") else None  # can't look inside WSL
        here = set()
        if self.context is not None:
            here = {c.split()[0].lower() for pc in self.context.project(cwd)[0].cmds if pc.kind != "readme" for c in list(pc.cmds.values())[:1]} \
                - {"npx", "python", "bundle"}
        used = Counter(it["command"].split()[0].lower() for it in self.retriever.memory.items if it.get("command", "").strip())
        yours = {t for t, n in used.most_common(12) if n >= 2}
        hits = lib.search(query, ex, flavor, cwd, PLATFORM, installed, here=here, yours=yours)
        if not hits:
            return []
        named = lib.mentioned(query)
        rest = [n for n in q_content if n not in {normalize(t) for t in named}]
        # you named a tool: recipes for another one ("npm install" when you said pnpm) step back
        if named and max(h.score for h in hits) > 0.45:
            for c in cands:
                if c.source == "kb" and not any(t in c.command.lower().replace("pnpm", "") or t in entry_words(by_id(c.entry_id)) for t in named):
                    c.score -= 0.3
        own = max((c for c in cands if c.source in ("kb", "project")), key=lambda c: c.score, default=None)
        roof = 9.0
        if own is not None:
            head = own.command.split()[0].lower() if own.command else ""
            vocab = entry_words(by_id(own.entry_id)) if own.entry_id else set(normalize(own.comment + " " + own.command).split())
            right_tool = not named or head in named or any(t in vocab for t in named)
            told = set(normalize(own.command).split())
            covered = all(n in vocab or n in told for n in rest)
            want = acts(query)
            right_tool = right_tool and (not want or bool(want & acts(own.comment + " " + own.command)))
            if right_tool and own.score >= 0.5 and covered:
                roof = own.score - 0.03
        ends = bool(STRONG_VERBS.search(query) or re.search(r"\bstop\b", query, re.I))
        out = []
        for i, h in enumerate(hits):
            score = h.score + LIB_BIAS
            danger = is_dangerous(h.command, cwd) or sounds_dangerous(h.desc, h.command)
            if danger and not destructive_ask:
                score -= 0.15
            if ends and not h.typed and not ENDS.search(f"{h.desc} {h.command}"):
                score -= 0.35     # "stop nginx" isn't answered by reloading it, nor "kill python" by starting it
            if any(ROOT_TARGET.match(t.strip("'\"")) for t in h.command.split()[1:]) and danger:
                continue
            comment = f"{h.tool}: {h.desc}" + (f"  ({h.tool.split()[0]} isn't installed)" if h.installed is False else "")
            out.append(Candidate(h.command, comment, "lib", score if h.typed else min(score, roof - 0.001 * i), "", danger, h.missing, h.unexplained))
        return out


def _in_git(cwd: str) -> bool:
    d = cwd
    for _ in range(30):
        if os.path.exists(os.path.join(d, ".git")):
            return True
        nd = os.path.dirname(d)
        if nd == d:
            return False
        d = nd
    return False


