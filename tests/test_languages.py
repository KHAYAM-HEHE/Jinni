"""Every language: the folder you're in + the way you'd say it -> the right command (PowerShell flavour)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("JINNI_HOME", tempfile.mkdtemp(prefix="jinni_home_"))

from jinni.shell import Shell  # noqa: E402

fails = []


def mk(files: dict) -> str:
    d = tempfile.mkdtemp(prefix="lang_")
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


FOLDERS = {
    "cpp": mk({"hello.cpp": "int main(){}"}),
    "c": mk({"prog.c": "int main(){}"}),
    "go": mk({"main.go": "package main\nfunc main(){}"}),
    "gomod": mk({"go.mod": "module demo\n", "main.go": "package main"}),
    "java": mk({"Main.java": "class Main { public static void main(String[] a){} }"}),
    "maven": mk({"pom.xml": "<project/>", "src/main/java/App.java": ""}),
    "py": mk({"app.py": "print(1)", "requirements.txt": "requests\n"}),
    "rust": mk({"main.rs": "fn main(){}"}),
    "cargo": mk({"Cargo.toml": "[package]\nname='x'", "src/main.rs": ""}),
    "ts": mk({"index.ts": "console.log(1)"}),
    "empty": mk({}),
}

CASES = [
    # ---- C / C++
    ("cpp", "g++ compile", "g++ -std=c++17 -Wall -g hello.cpp -o hello.exe"),
    ("cpp", "compile this", "g++ -std=c++17 -Wall -g hello.cpp -o hello.exe"),
    ("cpp", "compile and run", "g++ -std=c++17 -Wall -g hello.cpp -o hello.exe; if ($?) { .\\hello.exe }"),
    ("cpp", "run my c++ program", "g++ -std=c++17 -Wall -g hello.cpp -o hello.exe; if ($?) { .\\hello.exe }"),
    ("cpp", "compile with optimization", "g++ -std=c++17 -O2 hello.cpp -o hello.exe"),
    ("cpp", "compile all cpp files", "g++ -std=c++17 -Wall -g (Get-ChildItem *.cpp).Name -o main.exe"),
    ("cpp", "debug with gdb", "gdb hello.exe"),
    ("empty", "compile main.cpp", "g++ -std=c++17 -Wall -g main.cpp -o main.exe"),
    # creating a source file is not compiling it, even in a C++ folder
    ("cpp", "make file ammar.cpp", "New-Item -ItemType File -Path ammar.cpp"),
    ("cpp", "create ammar.cpp", "New-Item -ItemType File -Path ammar.cpp"),
    ("empty", "make file ammar.cpp", "New-Item -ItemType File -Path ammar.cpp"),
    ("go", "new file server.go", "New-Item -ItemType File -Path server.go"),
    ("java", "make a file called App.java", "New-Item -ItemType File -Path App.java"),
    ("c", "gcc compile", "gcc -Wall -g prog.c -o prog.exe"),
    ("c", "compile and run the c program", "gcc -Wall -g prog.c -o prog.exe; if ($?) { .\\prog.exe }"),
    ("empty", "gcc version", "gcc --version"),
    ("c", "gcc version", "gcc --version"),
    ("cpp", "g++ version", "g++ --version"),
    ("empty", "install g++", "winget install BrechtSanders.WinLibs.POSIX.UCRT"),
    # ---- Go
    ("go", "run main.go", "go run main.go"),
    ("go", "run the go program", "go run main.go"),
    ("go", "run this", "go run main.go"),
    ("gomod", "run it", "go run ."),
    ("gomod", "build it", "go build ./..."),
    ("gomod", "run the tests", "go test ./..."),
    ("empty", "go build", "go build ."),
    ("empty", "run go tests", "go test ./..."),
    ("empty", "go mod init demo", "go mod init demo"),
    ("empty", "start a new golang project called api", "go mod init api"),
    ("empty", "go get github.com/gin-gonic/gin", "go get github.com/gin-gonic/gin"),
    ("empty", "format go code", "go fmt ./..."),
    ("empty", "go version", "go version"),
    ("empty", "check golang version", "go version"),
    ("empty", "install go", "winget install GoLang.Go"),
    ("empty", "go to downloads", None),  # must stay a cd, not a Go recipe
    # ---- Java
    ("java", "run the java program", "javac Main.java; if ($?) { java Main }"),
    ("java", "compile and run", "javac Main.java; if ($?) { java Main }"),
    ("java", "compile java file", "javac Main.java"),
    ("empty", "javac Hello.java", "javac Hello.java"),
    ("empty", "run app.jar", "java -jar app.jar"),
    ("empty", "java version", "java -version"),
    ("empty", "compile all java files", "javac -d out (Get-ChildItem -Recurse -Filter *.java).FullName"),
    ("maven", "build the project", "mvn package"),
    ("maven", "run the tests", "mvn test"),
    ("empty", "mvn clean install", "mvn clean install"),
    ("empty", "install java", "winget install EclipseAdoptium.Temurin.21.JDK"),
    # ---- Python
    ("py", "run it", "python app.py"),
    ("py", "run pytest", "python -m pytest"),
    ("py", "format python code", "python -m black ."),
    ("py", "lint the code", "python -m ruff check ."),
    ("py", "make an exe from app.py", "pyinstaller --onefile app.py"),
    ("py", "debug app.py", "python -m pdb app.py"),
    ("py", "install dependencies", "python -m pip install -r requirements.txt"),
    ("empty", "install numpy", "pip install numpy"),
    ("empty", "run python module http.server", "python -m http.server"),
    ("empty", "start jupyter", "jupyter lab"),
    ("empty", "python version", "python --version"),
    ("empty", "install python", "winget install Python.Python.3.12"),
    # ---- Rust
    ("rust", "run main.rs", "rustc main.rs; if ($?) { .\\main.exe }"),
    ("cargo", "run it", "cargo run"),
    ("cargo", "run the tests", "cargo test"),
    ("empty", "cargo new hello", "cargo new hello"),
    ("empty", "add rust crate serde", "cargo add serde"),
    # ---- JS / TS / C#
    ("ts", "run index.ts", "npx tsx index.ts"),
    ("empty", "compile typescript", "npx tsc"),
    ("empty", "new node project", "npm init -y"),
    ("empty", "dotnet new console -n api", "dotnet new console -n api"),
    ("empty", "run c# program", "dotnet run"),
    ("empty", "add nuget package newtonsoft.json", "dotnet add package newtonsoft.json"),
    ("ts", "install express", "npm install express"),
    ("empty", "install express", "npm install express"),
    ("empty", "install requests", "pip install requests"),
    ("empty", "run script.rb", "ruby script.rb"),
    ("empty", "run index.php", "php index.php"),
]

# recipes whose program isn't installed rank lower, so check both a bare machine and one with everything
found = sh.engine.available
ok = 0
for everything, folder, q, want in [(e, *c) for e in (False, True) for c in CASES]:
    sh.engine.available = (lambda w: True) if everything else found
    got = top(q, FOLDERS[folder], 3)
    if want is None:
        good = bool(got) and got[0].lower().startswith(("cd ", "set-location", "sl "))
    else:
        good = bool(got) and got[0] == want
    ok += good
    if not good:
        fails.append(q)
        print(f"FAIL [{folder}{', all tools installed' if everything else ''}] {q!r}: want {want!r} got {got}")

for k, d in FOLDERS.items():
    if k != "empty" and not sh.context.project(d)[0].kinds:
        fails.append(f"kind:{k}")
        print(f"FAIL no project kind detected for {k}")

print(f"languages: {ok}/{2 * len(CASES)}" + ("" if not fails else f"  ({len(fails)} failed)"))
if not fails:
    print("languages: all passed")
sys.exit(1 if fails else 0)
