"""Things you can say, per language: powers `:examples [lang]` and the empty-line ideas in a project folder."""

EXAMPLES: dict[str, list[str]] = {
    "python": ["run it", "run app.py", "set up a virtual environment", "install requests",
               "install dependencies from requirements file", "run pytest", "format python code", "lint the code",
               "type check python", "debug app.py", "make an exe from app.py", "start jupyter",
               "run python module http.server", "python version"],
    "c++": ["compile and run my c++ program", "g++ compile", "compile hello.cpp", "compile all cpp files",
            "compile with optimization", "compile with clang", "debug with gdb", "build the cmake project", "run make",
            "install g++"],
    "c": ["compile and run the c program", "gcc compile", "compile prog.c", "debug with gdb", "gcc version"],
    "go": ["run main.go", "run the go program", "go build", "run go tests", "go test coverage",
           "start a new golang project called api", "go get github.com/gin-gonic/gin", "go mod tidy", "format go code",
           "go vet", "build go for linux", "go version", "install go"],
    "java": ["compile and run", "run the java program", "compile java file", "compile all java files",
             "run java source file directly", "run app.jar", "maven build", "mvn test", "mvn clean install",
             "new maven project called demo", "gradle build", "java version", "install java"],
    "rust": ["run main.rs", "cargo new hello", "cargo run", "cargo build --release", "run rust tests",
             "add rust crate serde", "format rust code", "lint rust code", "install rust"],
    "javascript": ["run hello.js", "new node project", "install express", "start the dev server", "npm test",
                   "new vite app called web", "install node"],
    "typescript": ["run index.ts", "compile typescript", "create tsconfig"],
    "c#": ["new c# project called api", "run c# program", "dotnet build", "dotnet test", "add nuget package newtonsoft.json",
           "install dotnet"],
    "kotlin": ["run kotlin file"],
    "ruby": ["run script.rb", "bundle install"],
    "php": ["run index.php", "php server", "composer install"],
    "docker": ["build docker image", "list docker containers", "bring the compose stack up", "docker version"],
    "git": ["what changed", "commit everything with message wip", "push", "new branch feature", "show recent commits"],
}

ALIASES = {"cpp": "c++", "cplusplus": "c++", "g++": "c++", "golang": "go", "py": "python", "js": "javascript",
           "node": "javascript", "ts": "typescript", "csharp": "c#", "cs": "c#", "dotnet": "c#", ".net": "c#",
           "rs": "rust", "jvm": "java", "kt": "kotlin", "rb": "ruby"}

# project kind (context.py) -> examples to try on an empty line when you have no history there yet
KIND_IDEAS = {
    "cpp": ["compile and run my c++ program", "compile c++ file", "debug with gdb"],
    "c": ["compile and run the c program", "gcc compile"],
    "go": ["run the go program", "go build", "run go tests"],
    "java": ["compile and run", "compile java file"],
    "rust": ["run main.rs", "cargo run"],
    "kotlin": ["run kotlin file"],
    "ruby": ["run ruby file"],
    "php": ["run php file", "php server"],
    "typescript": ["run typescript file", "compile typescript"],
    "dotnet": ["run c# program", "dotnet build"],
}


# a typical folder for each language, so `:examples go` shows Go answers wherever you are
SAMPLE_FILES = {"python": {"app.py": "", "requirements.txt": ""}, "c++": {"hello.cpp": ""}, "c": {"prog.c": ""},
                "go": {"main.go": ""}, "java": {"Main.java": ""}, "rust": {"main.rs": ""},
                "javascript": {"hello.js": ""}, "typescript": {"index.ts": ""}, "kotlin": {"Main.kt": ""},
                "ruby": {"script.rb": ""}, "php": {"index.php": ""}}


def lookup(lang: str) -> str | None:
    lang = lang.strip().lower()
    lang = ALIASES.get(lang, lang)
    return lang if lang in EXAMPLES else None
