"""Slot extraction (query -> typed values) and slot filling (entry + values -> command)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .kb import Entry, PLACEHOLDER_RE
from .quoting import Val, printable, quote, render_template
from .stacks import ALL_EXTS, runner_ext

STOPWORDS = set("""
a an the this that these those here there it its of in on at to for from by with into onto
me my mine i you your we our us please can could would should will shall do does did done
is are was were be been being am have has had what which who whom whose how when where why
all any some every each just only also then than so and or but if as up out over about
show list give tell find get display print let lets want need like make see view
now currently current named called inside within under using via one ones
""".split())

# words that carry intent but never slot values
GENERIC = set("""
version versions status info information help logs log config settings details
file files folder folders directory directories dir dirs path paths contents content
text line lines word words thing things everything something stuff item items
size sizes big bigger biggest large larger largest small smaller smallest huge
recursively recursive subfolders subdirectories sub new old older newer recent recently
day days week weeks month months hour hours minute minutes second seconds year years today yesterday
last first top bottom latest newest oldest most least more less
running process processes program programs app apps application
system computer pc machine windows linux
command commands output result results
mb gb kb tb bytes
kill stop start delete remove create make copy move open run install uninstall search go set unset
change rename show list find print check enter navigate launch execute close end terminate force
type add put write save append replace extract compress unzip zip tell
""".split())

EXT_WORDS = {
    "python": "py", "py": "py", "javascript": "js", "js": "js", "typescript": "ts", "ts": "ts",
    "text": "txt", "txt": "txt", "markdown": "md", "md": "md", "json": "json", "csv": "csv",
    "log": "log", "logs": "log", "pdf": "pdf", "pdfs": "pdf", "word": "docx", "docx": "docx", "excel": "xlsx",
    "xlsx": "xlsx", "java": "java", "c": "c", "cpp": "cpp", "c++": "cpp", "rust": "rs", "go": "go",
    "html": "html", "css": "css", "yaml": "yaml", "yml": "yml", "xml": "xml", "image": "jpg",
    "images": "jpg", "jpg": "jpg", "jpeg": "jpeg", "png": "png", "pngs": "png", "gif": "gif",
    "photo": "jpg", "photos": "jpg", "mp3": "mp3", "mp4": "mp4", "video": "mp4", "videos": "mp4",
    "zip": "zip", "zips": "zip", "exe": "exe", "binary": "exe", "binaries": "exe", "executable": "exe", "dll": "dll", "bat": "bat", "batch": "bat",
    "powershell": "ps1", "ps1": "ps1", "shell": "sh", "bash": "sh", "sh": "sh", "tmp": "tmp", "temp": "tmp",
    "backup": "bak", "bak": "bak", "pyc": "pyc", "ipynb": "ipynb", "notebook": "ipynb", "notebooks": "ipynb",
    "sql": "sql", "php": "php", "ruby": "rb", "kotlin": "kt", "swift": "swift", "toml": "toml",
    "ini": "ini", "config": "cfg", "svg": "svg", "wav": "wav", "iso": "iso", "dat": "dat",
}
# words that only count as an extension when followed by "file(s)"
EXT_NEED_FILES = {"text", "word", "c", "go", "image", "shell", "config", "backup", "temp", "log", "batch"}

TLDS = set("com org net io dev ai co edu gov uk us de in pk app me info biz xyz tv ly gg sh".split())

FILE_EXT_RE = r"[A-Za-z0-9]{1,8}"
KNOWN_FILE_EXTS = set(EXT_WORDS.values()) | set("""txt md py js ts json csv log pdf docx xlsx pptx java c cpp h hpp rs go
html htm css yaml yml xml jpg jpeg png gif mp3 mp4 zip exe dll bat ps1 sh tmp bak pyc ipynb sql php rb kt swift
toml ini cfg svg wav iso dat lock gz tgz tar 7z rar env conf jsx tsx vue mjs cjs whl msi apk dockerfile
jar cs cc cxx hxx kts gradle scala lua dart r pl tf hcl proto graphql svelte astro csproj sln fs fsproj vb asp
sqlite db parquet webp avif webm mkv mov flac ogg epub odt pem crt key csr patch diff wasm cbl csx jade scss sass less""".split()) | ALL_EXTS

SIZE_UNITS = {"b": 1, "kb": 1024, "k": 1024, "mb": 1024 ** 2, "m": 1024 ** 2, "gb": 1024 ** 3, "g": 1024 ** 3,
              "tb": 1024 ** 4, "t": 1024 ** 4, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3,
              "byte": 1, "bytes": 1, "kilobytes": 1024, "megabytes": 1024 ** 2, "megs": 1024 ** 2, "gigs": 1024 ** 3,
              "gigabytes": 1024 ** 3}
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100, "a": 1, "an": 1}


def known_folders() -> dict[str, str]:
    home = os.path.expanduser("~")
    return {
        "desktop": os.path.join(home, "Desktop"),
        "downloads": os.path.join(home, "Downloads"),
        "download": os.path.join(home, "Downloads"),
        "documents": os.path.join(home, "Documents"),
        "docs": os.path.join(home, "Documents"),
        "pictures": os.path.join(home, "Pictures"),
        "music": os.path.join(home, "Music"),
        "videos": os.path.join(home, "Videos"),
        "temp": os.environ.get("TEMP", "/tmp"),
    }


@dataclass
class Extraction:
    query: str
    masked: str = ""
    quoted: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    exts: list[str] = field(default_factory=list)
    sizes: list[int] = field(default_factory=list)
    days: list[str] = field(default_factory=list)
    secs: list[int] = field(default_factory=list)
    ports: list[str] = field(default_factory=list)
    hosts: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    envvars: list[str] = field(default_factory=list)
    named: list[str] = field(default_factory=list)
    residual: list[str] = field(default_factory=list)  # leftover content words (original case)

    def evidence(self) -> set[str]:
        ev = set()
        for k in ("urls", "paths", "files", "exts", "sizes", "days", "secs", "ports", "hosts", "quoted"):
            if getattr(self, k):
                ev.add(k)
        return ev


def _cwd_names(cwd: str) -> list[str]:
    try:
        return os.listdir(cwd)
    except OSError:
        return []


def extract(query: str, cwd: str | None = None) -> Extraction:
    cwd = cwd or os.getcwd()
    ex = Extraction(query=query)
    s = " " + query.strip() + " "
    names = _cwd_names(cwd)
    lower_names = {n.lower(): n for n in names}

    def mask(m: re.Match, token: str) -> str:
        return f" {token} "

    # quoted strings
    def q(m):
        ex.quoted.append(m.group(2))
        return " qtext "
    s = re.sub(r"(['\"`])(.+?)\1", q, s)

    # module paths (go get github.com/x/y, golang.org/x/tools/...) are packages, not folders
    def mp(m):
        ex.named.append(m.group(0).strip())
        return " qpkg "
    s = re.sub(r"(?<!\S)(?:github\.com|gitlab\.com|bitbucket\.org|golang\.org|gopkg\.in|google\.golang\.org|go\.uber\.org|"
               r"k8s\.io|sigs\.k8s\.io)/\S+", mp, s)

    # urls
    def u(m):
        ex.urls.append(m.group(0).strip())
        return " qurl "
    s = re.sub(r"\bhttps?://\S+|\bwww\.\S+", u, s)

    # user@host (ssh) -> keep for entry rx; mask host
    def uh(m):
        ex.hosts.append(m.group(2))
        ex.named.append(m.group(1))
        return " quserhost "
    s = re.sub(r"\b([\w.-]+)@([\w.-]+\.\w+|localhost)\b", uh, s)

    # path phrases
    folders = known_folders()
    phrase_map = [
        (r"\b(?:the\s+)?(?:parent|previous|upper)\s+(?:directory|folder|dir)\b|\bone level up\b", ".."),
        (r"\b(?:my\s+|the\s+)?home\s+(?:directory|folder|dir)\b", "~"),
        (r"\b(?:this|current|the current|present|same)\s+(?:directory|folder|dir|location)\b", "."),
    ]
    for rx, val in phrase_map:
        def pm(m, val=val):
            ex.paths.append(val)
            return " qpath "
        s = re.sub(rx, pm, s, flags=re.I)

    def kf(m):
        ex.paths.append(folders[m.group(2).lower()])
        return " qpath "
    s = re.sub(r"\b(my\s+|the\s+)?(desktop|downloads|download|documents|pictures|music|videos)(?:\s+(?:folder|directory|dir))?\b",
               kf, s, flags=re.I)

    # "the src folder" / "folder src"
    not_names = STOPWORDS | GENERIC | {"parent", "home", "root", "new", "empty", "whole", "entire", "same", "qpath", "qfile",
                                       "qtext", "another", "other", "different", "target", "destination", "source"}
    def nf(m):
        w = m.group(1)
        if w.lower() in not_names or w.startswith("q"):
            return m.group(0)
        ex.paths.append(w)
        return " qpath "
    s = re.sub(r"\b([\w.-]+)\s+(?:folder|directory|dir)\b", nf, s, flags=re.I)
    def fn(m):
        w = m.group(2)
        if w.lower() in not_names or w.startswith("q"):
            return m.group(0)
        ex.paths.append(w)
        return m.group(1) + " qpath "
    s = re.sub(r"\b(folder|directory|dir)\s+([\w.-]+)", fn, s, flags=re.I)

    # explicit paths: drive letters, ./ ../ ~/ /abs, foo\bar, foo/bar
    def p(m):
        tok = m.group(0).strip().rstrip(".,;")
        base = os.path.basename(tok.rstrip("\\/"))
        if "." in base and not tok.endswith(("\\", "/")) and base.split(".")[-1].lower() in KNOWN_FILE_EXTS:
            ex.files.append(tok)
            return " qfile "
        ex.paths.append(tok)
        return " qpath "
    s = re.sub(r"(?<!\S)(?:[A-Za-z]:[\\/]?\S*|\.{1,2}[\\/]\S*|~[\\/]?\S*|[\\/][\w.\\/-]+|[\w.-]+[\\/][\w.\\/-]*)(?!\S)", p, s)
    # bare '.' or '..'
    def dots(m):
        ex.paths.append(m.group(1))
        return " qpath "
    s = re.sub(r"(?<!\S)(\.\.?)(?!\S)", dots, s)

    # sizes
    def sz(m):
        num = float(m.group(1))
        unit = m.group(2).lower()
        ex.sizes.append(int(num * SIZE_UNITS.get(unit, 1)))
        return " qsize "
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(kib|mib|gib|kb|mb|gb|tb|kilobytes|megabytes|gigabytes|megs|gigs|bytes|byte|k|m|g|b)\b",
               sz, s, flags=re.I)

    # durations -> days and seconds
    def dur(m):
        n = m.group(1).lower()
        n = float(NUM_WORDS.get(n, n)) if not n.replace(".", "").isdigit() else float(n)
        unit = m.group(2).lower()
        mult_days = {"day": 1, "week": 7, "month": 30, "year": 365, "hour": 1 / 24, "minute": 1 / 1440, "min": 1 / 1440,
                     "second": 1 / 86400, "sec": 1 / 86400}
        mult_secs = {"day": 86400, "week": 604800, "month": 2592000, "year": 31536000, "hour": 3600, "minute": 60,
                     "min": 60, "second": 1, "sec": 1}
        key = unit.rstrip("s") if unit not in ("s",) else "sec"
        key = {"hr": "hour", "mins": "min"}.get(key, key)
        if key not in mult_days:
            return m.group(0)
        d = n * mult_days[key]
        ex.days.append(str(max(1, round(d))) if d >= 1 else "1")
        ex.secs.append(int(n * mult_secs[key]))
        return " qdur "
    s = re.sub(r"\b(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|a|an)\s*"
               r"(days?|weeks?|months?|years?|hours?|hrs?|minutes?|mins?|seconds?|secs?)\b", dur, s, flags=re.I)
    for rx, d in ((r"\btoday\b", "1"), (r"\byesterday\b", "2"), (r"\b(?:this|last|past)\s+week\b", "7"),
                  (r"\b(?:this|last|past)\s+month\b", "30"), (r"\b(?:this|last|past)\s+year\b", "365")):
        if re.search(rx, s, re.I):
            ex.days.append(d)
            s = re.sub(rx, " qdur ", s, flags=re.I)

    # ports
    def pt(m):
        ex.ports.append(m.group(1))
        return " qport "
    s = re.sub(r"\bport\s*(?:number\s*)?:?\s*(\d{2,5})\b", pt, s, flags=re.I)
    s = re.sub(r"(?<![\w.]):(\d{2,5})\b", pt, s)

    # IPs
    def ip(m):
        ex.hosts.append(m.group(0))
        return " qhost "
    s = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", ip, s)
    s = re.sub(r"\blocalhost\b", ip, s, flags=re.I)

    # dotted tokens: file vs host
    def dotted(m):
        tok = m.group(0).rstrip(".,;")
        lowtok = tok.lower()
        ext = lowtok.rsplit(".", 1)[-1]
        if lowtok in lower_names and os.path.isfile(os.path.join(cwd, lower_names[lowtok])):
            ex.files.append(lower_names[lowtok])
            return " qfile "
        if lowtok in lower_names:
            ex.paths.append(lower_names[lowtok])
            return " qpath "
        if ext in TLDS and ext not in KNOWN_FILE_EXTS - {"sh"}:
            ex.hosts.append(tok)
            return " qhost "
        if tok.startswith("*."):
            ex.exts.append(tok[2:].lower())
            return " qext "
        if tok.startswith("."):
            ex.exts.append(tok[1:].lower())
            return " qext "
        ex.files.append(tok)
        return " qfile "
    s = re.sub(r"(?<!\S)\*?[\w-]*\.[A-Za-z0-9]{1,8}(?:\.[A-Za-z0-9]{1,8})?(?!\S)", dotted, s)

    # extension words (python files, pdfs, .txt)
    def ew(m):
        w = m.group(1).lower()
        ex.exts.append(EXT_WORDS.get(w, w))
        return " qext " + (m.group(2) or "")
    s = re.sub(r"\b(" + "|".join(re.escape(w) for w in sorted(EXT_WORDS, key=len, reverse=True)) + r")\s+(files?|scripts?|documents?|docs?)\b",
               ew, s, flags=re.I)
    def ew2(m):
        w = m.group(1).lower()
        if w in EXT_NEED_FILES:
            return m.group(0)
        if w in ("python", "java", "rust", "go", "javascript", "typescript", "ruby", "swift", "kotlin", "php", "bash",
                 "shell", "powershell", "docker", "sh", "zip", "notebook"):
            return m.group(0)  # language/tool names are ambiguous without "files"
        ex.exts.append(EXT_WORDS[w])
        return " qext "
    s = re.sub(r"\b(" + "|".join(re.escape(w) for w in EXT_WORDS if len(w) > 2) + r")\b", ew2, s, flags=re.I)

    # "named X" / "called X"
    for m in re.finditer(r"\b(?:named|called|titled|name)\s+([\w.\-]+)", s, re.I):
        if not m.group(1).startswith("q"):
            ex.named.append(m.group(1))

    # env vars: ALL_CAPS tokens
    for m in re.finditer(r"(?<![\w$%])\$?%?([A-Z][A-Z0-9_]{1,})%?\b", query):
        tok = m.group(1)
        if tok.lower() not in SIZE_UNITS and tok not in ("I", "OK", "PC", "IP", "URL", "CPU", "GPU", "RAM", "DNS", "PDF", "SSH",
                                                          "USB", "API", "JSON", "CSV", "WSL", "UUID", "MD5", "SHA"):
            ex.envvars.append(tok)

    # numbers (n, pid, port fallback)
    def num(m):
        ex.numbers.append(m.group(0))
        return " qnum "
    s = re.sub(r"(?<![\w.])\d+(?![\w.])", num, s)
    for w, v in NUM_WORDS.items():
        if v > 1 and re.search(rf"\b(?:top|first|last|bottom)\s+{w}\b", s, re.I):
            ex.numbers.append(str(v))

    ex.masked = re.sub(r"\s+", " ", s).strip()
    toks = re.findall(r"[A-Za-z0-9_+#.\-]+", ex.masked)
    ex.residual = [t for t in toks if not t.startswith("q") or t.lower() not in
                   {"qtext", "qurl", "qpath", "qfile", "qsize", "qdur", "qport", "qhost", "qext", "qnum", "quserhost"}]
    ex.residual = [t for t in ex.residual if t.lower() not in STOPWORDS and t.lower() not in NUM_WORDS]
    return ex


def retrieval_text(ex: Extraction) -> str:
    """Masked query with slot tokens turned into type words - better for retrieval."""
    rep = {"qpkg": "package", "qtext": "text", "qurl": "url", "qpath": "folder", "qfile": "file", "qsize": "size", "qdur": "days",
           "qport": "port", "qhost": "host", "qext": "extension", "qnum": "", "quserhost": "user host"}
    return " ".join(rep.get(t, t) for t in ex.masked.split()).strip()


# ------------------------------------------------------------------ filling

_vocab_cache: dict[str, set[str]] = {}


def _norm(w: str) -> str:
    w = w.lower()
    for suf in ("ing", "es", "ed", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def entry_vocab(e: Entry) -> set[str]:
    v = _vocab_cache.get(e.id)
    if v is None:
        text = " ".join(e.intents) + " " + PLACEHOLDER_RE.sub(" ", e.comment) + " " + e.id.replace("_", " ")
        v = {_norm(t) for t in re.findall(r"[A-Za-z0-9+#\-]+", text)}
        # the command's own words ("tree" in `tree /f`) are never the value you meant
        for c in e.cmds.values():
            v |= {_norm(t) for t in re.findall(r"[A-Za-z][A-Za-z0-9+#]+", PLACEHOLDER_RE.sub(" ", c)) if len(t) > 2}
        _vocab_cache[e.id] = v
    return v


TEXT_TRIGGERS = r"(?:containing|contains|contain|with the text|with text|the text|text|the word|word|for|matching|that says|saying|mentions?|mentioning|includes?|including)"


@dataclass
class Filled:
    values: dict[str, str | None]
    from_query: set[str]
    missing: list[str]
    rx_hits: set[str] = field(default_factory=set)


# run-a-program recipes: which file type the tool runs
RUNNER_EXT = [(r"^python3?\s+\{\{file\}\}", ".py"), (r"^node\s+\{\{file\}\}", ".js"), (r"^(?:ts-node|npx tsx)\s+\{\{file\}\}", ".ts"),
              (r"^(?:bash|sh)\s+\{\{file\}\}", ".sh"), (r"^go run\s+\{\{file\}\}", ".go"),
              (r"-File\s+\{\{file\}\}|^&\s*\.\\\{\{file\}\}", ".ps1"),
              (r"^(?:g\+\+|clang\+\+)\s.*\{\{file\}\}", (".cpp", ".cc", ".cxx")),
              (r"^(?:gcc|clang)\s.*\{\{file\}\}", ".c"),
              (r"^go (?:run|build)\s+\{\{file\}\}", ".go"), (r"^java -jar\s+\{\{file\}\}", ".jar"),
              (r"^javac?\s+\{\{file\}\}", ".java"), (r"^kotlinc\s+\{\{file\}\}", ".kt"),
              (r"^rustc\s+\{\{file\}\}", ".rs"), (r"^ruby\s+\{\{file\}\}", ".rb"), (r"^php\s+\{\{file\}\}", ".php"),
              (r"^gdb\s+(?:\./)?\{\{file:stem\}\}", (".cpp", ".cc", ".cxx", ".c")), (r"^uvicorn\s+\{\{file", ".py"),
              (r"^(?:pyinstaller --onefile|python3? -m (?:pdb|py_compile))\s+\{\{file\}\}", ".py"),
              (r"^(?:Start-Process\s+|start /b\s+|nohup\s+)python3?\s+\{\{file\}\}", ".py")] + runner_ext()
ENTRY_NAMES = ("run", "main", "app", "start", "server", "index", "manage", "cli", "__main__")


def guess_entry_file(template: str, cwd: str) -> str | None:
    """`start python program` in a folder with run.py -> run.py. Only for recipes that *run* a file."""
    ext = next((x for rx, x in RUNNER_EXT if re.search(rx, template.strip(), re.I)), None)
    if not ext:
        return None
    files = [n for n in _cwd_names(cwd) if n.lower().endswith(ext) and os.path.isfile(os.path.join(cwd, n))]
    if len(files) == 1:
        return files[0]
    by_stem = {os.path.splitext(n)[0].lower(): n for n in files}
    for stem in ENTRY_NAMES:
        if stem in by_stem:
            return by_stem[stem]
    return None


def fill(e: Entry, flavor: str, ex: Extraction, cwd: str | None = None) -> Filled:
    cwd = cwd or os.getcwd()
    slots = e.slots(flavor)
    values: dict[str, str | None] = {}
    from_query: set[str] = set()

    # entry regexes first
    for r in e.rx:
        m = r.search(ex.query)
        if m:
            for k, v in m.groupdict().items():
                if v and k in slots and k not in values:
                    v = v.strip().strip("'\"`")
                    if e.slot_info(k)[0] == "path" and v.lower() in known_folders():
                        v = known_folders()[v.lower()]
                    if e.slot_info(k)[0] == "ext":     # "to markdown" -> .md
                        v = EXT_WORDS.get(v.lower(), v)
                    values[k] = v
                    from_query.add(k)

    q = {
        "paths": [p for p in ex.paths], "files": list(ex.files), "exts": list(ex.exts), "sizes": list(ex.sizes),
        "days": list(ex.days), "secs": list(ex.secs), "ports": list(ex.ports), "hosts": list(ex.hosts),
        "numbers": list(ex.numbers), "quoted": list(ex.quoted), "urls": list(ex.urls), "envvars": list(ex.envvars),
        "named": list(ex.named),
    }
    # values already used by rx shouldn't be reused
    used = set(values.values())
    for k in q:
        q[k] = [v for v in q[k] if str(v) not in used]

    vocab = entry_vocab(e)
    # "show folder tree": a bare word that names this very recipe is not a folder - unless there is one
    for key in ("paths", "files"):
        q[key] = [v for v in q[key] if not (re.fullmatch(r"[A-Za-z]+", str(v)) and _norm(str(v)) in vocab
                                            and not os.path.exists(os.path.join(cwd, str(v))))]
    residual = [t for t in ex.residual if _norm(t) not in vocab and t.lower() not in GENERIC and str(t) not in used]
    has_file_slot = any(e.slot_info(s)[0] == "file" for s in slots)
    path_like_slots = [s for s in slots if e.slot_info(s)[0] == "path"]

    def pop(key):
        return q[key].pop(0) if q[key] else None

    def take_residual(all_=False):
        nonlocal residual
        if not residual:
            return None
        if all_:
            v = " ".join(residual)
            residual = []
            return v
        return residual.pop(0)

    strong: set[str] = set()

    def text_value():
        if q["quoted"]:
            strong.add("text")
            return pop("quoted")
        m = re.search(TEXT_TRIGGERS + r"\s+(.+?)(?:\s+(?:in|inside|within|under|from|across)\b.*)?$",
                      ex.query, re.I)
        if m:
            val = m.group(1).strip()
            val = re.sub(r"^(?:the\s+)?(?:word|words|text|string|phrase|term|line)\s+", "", val, flags=re.I).strip()
            # don't capture slot-ish words
            if val and val.lower() not in GENERIC and not re.fullmatch(r"(?:all|the|files?|folders?)", val, re.I):
                strong.add("text")
                return val
        return take_residual(all_=True)

    for s in slots:
        if s in values:
            continue
        typ, default = e.slot_info(s)
        v = None
        if typ == "path":
            v = pop("paths")
            if v is None and (not has_file_slot) and q["files"] and s in ("target", "src", "dst"):
                v = pop("files")
            if v is None and s in ("target", "src", "dst"):
                v = pop("named")
            if v is None and s in ("target", "src", "dst") and default is None:
                r = take_residual()
                if r:
                    v = r
        elif typ == "file":
            v = pop("files") or pop("named") or pop("quoted")
            if v is None and residual:
                # match a residual token to an existing file name in cwd
                for tok in list(residual):
                    for n in _cwd_names(cwd):
                        if n.lower() == tok.lower() or n.lower().startswith(tok.lower() + "."):
                            v = n
                            residual.remove(tok)
                            break
                    if v:
                        break
            if v is None and residual and e.id in ("touch", "rm_file", "cat", "edit"):
                v = take_residual()
            if v is None:
                v = guess_entry_file(e.template(flavor) or "", cwd)
        elif typ == "ext":
            v = pop("exts")
        elif typ == "text":
            v = text_value()
            if "text" in strong:
                strong.discard("text")
                strong.add(s)
        elif typ == "name":
            v = pop("named") or pop("quoted") or take_residual()
            if v is None and q["paths"] and not path_like_slots and q["paths"][0] not in (".", "..", "~"):
                v = pop("paths")
            if v is None and q["files"] and not has_file_slot:
                v = pop("files")
            if v is None and q["hosts"] and s not in ("user",):
                v = pop("hosts")
        elif typ == "names":
            v = take_residual(all_=True) or pop("named") or pop("quoted")
        elif typ == "rxname":
            v = None  # only the recipe's own pattern ("called X") fills it; otherwise the default
        elif typ == "envvar":
            v = pop("envvars") or pop("named")
            if v is None and residual:
                v = take_residual().upper()
        elif typ == "number":
            v = pop("numbers")
        elif typ == "size":
            v = pop("sizes")
            if v is None and q["numbers"]:
                v = int(q["numbers"].pop(0)) * 1024 ** 2  # bare number -> MB
            v = str(v) if v is not None else None
        elif typ == "days":
            v = pop("days")
            if v is None and q["numbers"]:
                v = pop("numbers")
        elif typ == "secs":
            v = pop("secs")
            if v is None and q["numbers"]:
                v = pop("numbers")
            v = str(v) if v is not None else None
        elif typ == "port":
            v = pop("ports")
            if v is None:
                for i, n in enumerate(q["numbers"]):
                    if 2 <= len(n) <= 5:
                        v = q["numbers"].pop(i)
                        break
        elif typ == "host":
            v = pop("hosts")
            if v is None and q["urls"]:
                v = re.sub(r"^https?://", "", pop("urls")).split("/")[0]
            if v is None:
                v = take_residual()
        elif typ == "url":
            v = pop("urls")
            if v is None and q["hosts"]:
                v = "https://" + pop("hosts")
        if v is not None and v != "":
            values[s] = str(v)
            from_query.add(s)
        else:
            values[s] = default
    if "archive" in slots and "archive" not in from_query and values.get("src") not in (None, ".", "..", "~"):
        values["archive"] = os.path.basename(str(values["src"]).rstrip("\\/")) or "archive"
    missing = [s for s in slots if values.get(s) is None]
    rx_hits = {k for r in e.rx if (m := r.search(ex.query)) for k, v in m.groupdict().items() if v}
    return Filled(values, from_query, missing, rx_hits | strong)


# ------------------------------------------------------------------ rendering

def human_size(n: int) -> str:
    for unit, mult in (("TB", 1024 ** 4), ("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= mult:
            v = n / mult
            return f"{v:g}{unit}" if v == int(v) else f"{v:.1f}{unit}"
    return f"{n}B"


def parse_size(v: str) -> int:
    if v.isdigit():
        return int(v)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([A-Za-z]+)", v.strip())
    if m:
        return int(float(m.group(1)) * SIZE_UNITS.get(m.group(2).lower(), 1))
    return 0


BASH_STYLE = "wsl"  # set by the executor: 'wsl' -> /mnt/c/..., 'git' -> /c/...


def win_to_wsl(p: str) -> str:
    m = re.match(r"^([A-Za-z]):[\\/]?(.*)$", p)
    if m:
        prefix = "/" if BASH_STYLE == "git" else "/mnt/"
        return f"{prefix}{m.group(1).lower()}/" + m.group(2).replace("\\", "/")
    return p.replace("\\", "/")


# sites people open by name
SITES = {"youtube": "youtube.com", "google": "google.com", "github": "github.com", "gmail": "mail.google.com",
         "reddit": "reddit.com", "twitter": "x.com", "x": "x.com", "linkedin": "linkedin.com",
         "stackoverflow": "stackoverflow.com", "wikipedia": "wikipedia.org", "netflix": "netflix.com",
         "spotify": "open.spotify.com", "chatgpt": "chatgpt.com", "claude": "claude.ai", "whatsapp": "web.whatsapp.com",
         "facebook": "facebook.com", "instagram": "instagram.com", "amazon": "amazon.com", "maps": "maps.google.com",
         "drive": "drive.google.com", "outlook": "outlook.live.com", "npm": "npmjs.com", "pypi": "pypi.org"}


def _comment_value(e: Entry, slot: str, value: str | None, fmt: str | None) -> str:
    """The value as the comment shows it."""
    typ, _ = e.slot_info(slot)
    if value is None:
        return f"<{slot}>"
    if typ == "size":
        return human_size(parse_size(value))
    if fmt == "url":
        return _as_url(value)
    if typ == "host" and "." not in value and value.lower() in SITES:
        return SITES[value.lower()]
    if slot == "dirs":
        return " ".join(_names(value))
    if typ == "secs" and value.isdigit():
        n = int(value)
        return f"{n // 3600}h {n % 3600 // 60}m" if n >= 3600 else (f"{n // 60} min" if n >= 60 else f"{n}")
    if typ in ("path", "file"):
        if fmt in ("stem", "ext"):
            return _stem_of(value) if fmt == "stem" else os.path.splitext(value)[1]
        return {".": "the current directory", "..": "the parent directory", "~": "your home folder"}.get(value, value)
    if typ == "city" or slot == "city":
        return f"for {value}" if value else "for your location"
    return value


def _as_url(value: str) -> str:
    """"youtube" -> https://youtube.com, "github.com/x" -> https://github.com/x"""
    v = value.strip().strip("'\"")
    if "://" in v:
        return v
    host = v.split("/")[0]
    if "." not in host:
        v = SITES.get(host.lower(), host.lower() + ".com") + v[len(host):]
    return "https://" + v


def _names(value: str) -> list[str]:
    """"src, docs and tests" -> [src, docs, tests]"""
    return [p for p in re.split(r"\s*,\s*|\s+and\s+|\s+", value.strip()) if p and p.lower() != "and"]


def _stem_of(value: str) -> str:
    return os.path.splitext(os.path.basename(value.strip("'\"")))[0] or "a"


def _shell_path(v: str, flavor: str) -> str:
    if flavor == "sh":
        if v.startswith(os.path.expanduser("~")) or re.match(r"^[A-Za-z]:", v):
            return win_to_wsl(v)
        return v if os.name != "nt" else v.replace("\\", "/")
    if flavor == "cmd":
        if v == "~" or v.startswith(("~\\", "~/")):
            v = "%USERPROFILE%" + v[1:]
        return v.replace("/", "\\") if not v.startswith("http") else v
    return v


# characters with a meaning in sed / PowerShell -replace: "replace a.b with x" means the text a.b
_SED_FIND = re.compile(r"([\\/.*\[\]^$])")
_SED_WITH = re.compile(r"([\\/&])")
_PS_FIND = re.compile(r"([\\.$^{\[(|)*+?])")


def _command_value(e: Entry, slot: str, value: str | None, fmt: str | None, flavor: str) -> Val | None:
    """The value for the command; render_template then escapes it for the spot it lands in."""
    typ, _ = e.slot_info(slot)
    if value is None:
        return None
    if typ == "size":
        n = parse_size(value)
        if fmt == "find":
            if n % (1024 ** 3) == 0:
                return Val(f"{n // 1024 ** 3}G")
            return Val(f"{n // 1024 ** 2}M" if n % (1024 ** 2) == 0 else f"{max(1, n // 1024)}k")
        h = human_size(n)
        return Val(h if flavor in ("ps", "cmd") and h[-2:] in ("KB", "MB", "GB", "TB") and "." not in h else str(n))
    if typ in ("number", "days", "secs", "port"):
        m = re.search(r"\d+(?:\.\d+)?", value)
        if not m:
            return None  # leave <pid> to fill in; never guess (`kill 0` ends the whole session)
        digits = m.group(0)
        return Val(str(max(1, int(float(digits)) // 60)) if fmt == "mins" else digits)
    if typ == "ext":  # also lands in places like ${f%.ext}, where quotes mean something else
        return Val(re.sub(r"[^\w.+*?-]", "", value))
    if typ == "envvar":
        return Val(re.sub(r"[^\w()]" if flavor == "cmd" else r"\W", "", value))
    if e.id in ("redirect_out", "time_cmd") and slot == "text":
        return Val(value, "raw")  # "save the output of <command>": the value *is* a command
    if fmt == "url":
        return Val(_as_url(value))
    if typ == "host" and "." not in value and value.lower() in SITES:  # "is google up" -> google.com
        return Val(SITES[value.lower()])
    if slot == "dirs" or typ == "names" and re.search(r"(?<!\S)\{\{" + slot + r"(?::\w+)?\}\}(?!\S)", e.template(flavor) or ""):
        parts = _names(value) if slot == "dirs" else value.split()
        return Val((", " if fmt == "comma" else " ").join(quote(p, flavor) for p in parts), "done")
    if fmt == "q":  # web search terms, percent-encoded
        from urllib.parse import quote_plus
        return Val(quote_plus(value.strip().strip("'\"")), "done")
    if slot in ("old", "new"):
        if flavor == "sh":
            return Val((_SED_FIND if slot == "old" else _SED_WITH).sub(r"\\\1", value))
        return Val(_PS_FIND.sub(r"\\\1", value) if slot == "old" else value.replace("$", "$$"))
    if fmt == "ext":  # clip.mp4 -> .mp4
        return Val(os.path.splitext(value.strip("'\""))[1], "path")
    if typ in ("path", "file"):  # stem: main.cpp -> main (output name of a compiled program)
        return Val(_stem_of(value) if fmt == "stem" else _shell_path(value, flavor), "path")
    if typ == "city" or slot == "city":
        return Val(value.replace(" ", "+"))
    return Val(value)


def render(e: Entry, flavor: str, filled: Filled) -> tuple[str, str]:
    cmd = render_template(e.template(flavor) or "", flavor,
                          lambda slot, fmt: _command_value(e, slot, filled.values.get(slot), fmt, flavor))
    comment = printable(PLACEHOLDER_RE.sub(
        lambda m: _comment_value(e, m.group(1), filled.values.get(m.group(1)), m.group(2)), e.comment))
    if e.id == "version_of":  # the few tools that don't take --version
        cmd = re.sub(r"^go --version$", "go version", cmd)
        cmd = re.sub(r"^(java|javac) --version$", r"\1 -version", cmd)
    return cmd, comment
