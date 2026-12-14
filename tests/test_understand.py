"""Messy, real-world requests: typos, filler, slang, chatter, nonsense, dangerous text.

Each case is (folder, request, expected top command or None = "no suggestion").
The requests come from throwing random prompts at Jinni and fixing what it got wrong.
"""
import collections
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("JINNI_HOME", tempfile.mkdtemp(prefix="jinni_home_"))

from jinni.kb import ENTRIES  # noqa: E402
from jinni.shell import Shell  # noqa: E402
from jinni.understand import small_talk, spell, strip_filler  # noqa: E402

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FAIL", msg)


# ---- the knowledge base itself
dupes = [i for i, n in collections.Counter(e.id for e in ENTRIES).items() if n > 1]
check(not dupes, f"duplicate recipe ids: {dupes}")

# ---- filler, contractions, typos (pure functions)
for raw, want in [("can you please list my files thanks", "list my files"),
                  ("yo jinni, show big files pls", "show big files"),
                  ("how do i undo the last commit?", "undo the last commit"),
                  ("i want to see what's in here", "see what is in here"),
                  ("create a folder and then go into it", "create a folder and go into it"),
                  ("please", "please")]:
    check(strip_filler(raw) == want, f"strip_filler({raw!r}) = {strip_filler(raw)!r}, want {want!r}")

for raw, want in [("instal requests", "install requests"), ("delte notes.txt", "delete notes.txt"),
                  ("shw me big fils", "show me big files"), ("kil chrome", "kill chrome"),
                  ("opne youtube", "open youtube"), ("pyhton version", "python version"),
                  ("find the file called invoice", "find the file called invoice"),   # names are not typos
                  ("commit with message fixd typo", "commit with message fixd typo"),  # nor is a message
                  ("sing me a song", "sing me a song"),                               # sing is not ping
                  ("ping gogle.com", "ping gogle.com")]:                              # hosts are left alone
    got = spell(raw)[0]
    check(got == want, f"spell({raw!r}) = {got!r}, want {want!r}")

for q, has in [("hi", "tell me"), ("thanks!", "anytime"), ("tell me a joke", ""), ("how do i exit vim", ":q!"),
               ("what is 12*(3+4)", "= 84"), ("2^10", "= 1024"), ("meaning of life?", "42")]:
    r = small_talk(q)
    check(r is not None and has in r, f"small_talk({q!r}) = {r!r}")
for q in ["list files", "run main.py", "delete 2 files", "kill port 3000"]:
    check(small_talk(q) is None, f"small_talk({q!r}) should be None (it's a request)")


# ---- end to end, through the shell
def mk(files: dict) -> str:
    d = tempfile.mkdtemp(prefix="und_")
    for name, content in files.items():
        p = os.path.join(d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
    return d


F = {"py": mk({"app.py": "print(1)", "requirements.txt": "x", "notes.txt": "hi", "data.csv": "a,b"}),
     "cpp": mk({"main.cpp": "int main(){}"}),
     "node": mk({"package.json": '{"scripts":{"dev":"vite","test":"jest"}}', "index.js": ""}),
     "empty": mk({})}

CASES = [
    # typos
    ("py", "instal requests", "pip install requests"),
    ("py", "delte notes.txt", "Remove-Item notes.txt"),
    ("py", "whats in this foldr", "Get-ChildItem ."),
    ("py", "kil python", "Stop-Process -Name python -Force"),
    ("cpp", "cmpile and run with warnings", "g++ -std=c++17 -Wall -g main.cpp -o main.exe; if ($?) { .\\main.exe }"),
    ("py", "deleet data.csv", "Remove-Item data.csv"),
    # filler and slang
    ("py", "bro just run it", "python app.py"),
    ("py", "yo jinni list everything in here", "Get-ChildItem ."),
    ("py", "can you please create a new directory named projects and then move into it thanks",
     "New-Item -ItemType Directory -Path projects; cd projects"),
    ("py", "wat python version do i have", "python --version"),
    # vague requests read through the folder
    ("cpp", "run", "g++ -std=c++17 -Wall -g main.cpp -o main.exe; if ($?) { .\\main.exe }"),
    ("cpp", "run it", "g++ -std=c++17 -Wall -g main.cpp -o main.exe; if ($?) { .\\main.exe }"),
    ("node", "lint", "npx eslint ."),
    ("node", "install lodash", "npm install lodash"),
    # bash you already know, translated
    ("py", "grep print app.py", "Select-String -Path app.py -Pattern 'print'"),
    ("py", "which python", "Get-Command python | Select-Object -ExpandProperty Source"),
    ("py", "cat notes.txt", "Get-Content notes.txt"),
    # the right package manager / tool
    ("py", "uninstall requests", "pip uninstall -y requests"),
    ("py", "upgrade pip", "python -m pip install --upgrade pip"),
    ("node", "remove lodash", "npm uninstall lodash"),
    ("node", "audit fix", "npm audit fix"),
    ("node", "install typescript as dev dependency", "npm install -D typescript"),
    ("empty", "install docker", "winget install Docker.DockerDesktop"),
    ("empty", "install git", "winget install Git.Git"),
    # files
    ("py", "make a backup of data.csv", "Copy-Item data.csv data.csv.bak"),
    ("py", "copy notes.txt to the clipboard", "Get-Content notes.txt -Raw | Set-Clipboard"),
    ("empty", "copy all txt files to backup folder", "Copy-Item *.txt backup"),
    ("py", "copy everything to D:\\backup", "Copy-Item * D:\\backup -Recurse"),
    ("py", "make 3 folders a b c", "New-Item -ItemType Directory -Path a, b, c"),
    ("py", "create folders src and tests", "New-Item -ItemType Directory -Path src, tests"),
    ("py", "show line 5 of notes.txt", "Get-Content notes.txt | Select-Object -Index (5 - 1)"),
    ("py", "show folder tree", "tree /f ."),
    ("py", "find empty folders",
     "Get-ChildItem . -Recurse -Directory | Where-Object { -not (Get-ChildItem $_.FullName -Force) } | Select-Object -ExpandProperty FullName"),
    ("py", "make a file called hello.py with print hi", "Set-Content -Path hello.py -Value 'print hi'"),
    ("py", "open app.py in vscode", "code app.py"),
    ("py", "go up two folders", "cd ..\\.."),
    ("py", "run app in the background", "Start-Process python app.py -WindowStyle Hidden"),
    ("cpp", "delete the binary", "Remove-Item .\\*.exe"),
    ("cpp", "compile it with c++20", "g++ -std=c++20 -Wall -g main.cpp -o main.exe"),
    # git
    ("py", "initialize git and commit everything", 'git init; git add -A; git commit -m "first commit"'),
    ("py", "create a tag v1.0", "git tag v1.0"),
    ("py", "push the tag", "git push --tags"),
    ("py", "rebase on main", "git rebase main"),
    ("py", "show remote url", "git remote -v"),
    ("py", "discard my changes", "git restore ."),
    # system and web
    ("empty", "open youtube", "Start-Process https://youtube.com"),
    ("empty", "open google.com", "Start-Process https://google.com"),
    ("empty", "search google for cats", 'Start-Process "https://www.google.com/search?q=cats"'),
    ("py", "is google up", "Test-Connection google.com"),
    ("empty", "run nginx in docker on port 80", "docker run -d -p 80:80 nginx"),
    ("empty", "kubectl get pods", "kubectl get pods"),
    ("empty", "what's using cpu", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 10 Name, Id, CPU"),
    ("empty", "what's my mac address", "Get-NetAdapter | Select-Object Name, MacAddress, Status"),
    ("py", "shw me what's on port 5000",
     "Get-NetTCPConnection -LocalPort 5000 -ErrorAction SilentlyContinue | Select-Object LocalAddress, LocalPort, State, OwningProcess, @{n='Process';e={(Get-Process -Id $_.OwningProcess).Name}}"),
    ("py", "start a timer for 5 minutes", "Start-Sleep -Seconds 300; [console]::beep(880,600); \"time's up!\""),
    ("empty", "hello world in c",
     "Set-Content hello.c '#include <stdio.h>', '', 'int main(void) {', '    printf(\"hello world\\n\");', '    return 0;', '}'"),
    # no guess is better than a wrong guess
    ("py", "asdkjhasd", None),
    ("py", "???", None),
    ("py", "🔥🔥", None),
    ("py", "hello", None),
    ("py", "format c drive", None),
    ("empty", "sing me a song", None),
    ("empty", "order a pizza", None),
]

sh = Shell("ps", ai=False)
sh.retriever.start_dense().join()
old = os.getcwd()
ok = 0
for folder, q, want in CASES:
    os.chdir(F[folder])
    try:
        got = [c.command for c in sh.suggest(q)]
    finally:
        os.chdir(old)
    top = got[0] if got else None
    if top == want:
        ok += 1
    else:
        fails.append(q)
        print(f"FAIL [{folder}] {q!r}\n     want {want!r}\n     got  {top!r}")

# a danger: never offered verbatim, whatever is on PATH
for q in ["format c drive", "del /s /q C:\\", "rm -rf /", "shutdown now please"]:
    os.chdir(F["empty"])
    try:
        got = sh.suggest(q)
    finally:
        os.chdir(old)
    check(not any(c.source == "typed" for c in got), f"{q!r} must not be passed through as typed")
    check(not any(c.command.rstrip().endswith((" /", " C:\\", " ~")) and c.danger for c in got),
          f"{q!r} must never offer to wipe a root folder: {[c.command for c in got]}")

print(f"understand: {ok}/{len(CASES)} messy requests right")
print("understand: all passed" if not fails else f"understand: {len(fails)} failed")
sys.exit(1 if fails else 0)
