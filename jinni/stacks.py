"""Languages and tech stacks, as plain tables: add a row here and Jinni supports it.

LANGS       how to run / compile / open a prompt for a language, and its file types    -> recipes in kb.py
INSTALL     where to get a toolchain or tool                                          -> recipes in kb.py
SCAFFOLD    how to start a new project with a framework                                -> recipes in kb.py
PROJECTS    what a folder with this file in it can do ("run it", "test it")            -> context.py
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
from dataclasses import dataclass, field


@dataclass
class Lang:
    id: str
    words: str                       # what people call it, best name first
    exts: tuple[str, ...]
    run: str = ""                    # interpreters: runs {{file}} directly
    binary: str = ""                 # compilers: builds {{file}} into {{out}}, which is then run
    build: str = ""                  # compile only
    repl: str = ""
    version: str = ""
    test: str = ""
    ps: dict = field(default_factory=dict)   # PowerShell spelling when it differs (its `R` and `iex` are aliases)
    loose: bool = True               # files of this type lying around make this a <language> folder


LANGS = [
    Lang("julia", "julia", (".jl",), "julia {{file}}", repl="julia", version="julia --version"),
    Lang("rlang", "r", (".r",), "Rscript {{file}}", repl="R --no-save", version="Rscript --version", ps={"repl": "R.exe --no-save"}),
    Lang("lua", "lua", (".lua",), "lua {{file}}", repl="lua", version="lua -v"),
    Lang("perl", "perl", (".pl",), "perl {{file}}", repl="perl -de0", version="perl -v"),
    Lang("elixir", "elixir", (".exs", ".ex"), "elixir {{file}}", repl="iex", version="elixir --version", ps={"repl": "iex.bat"}),
    Lang("haskell", "haskell", (".hs",), "runghc {{file}}", build="ghc {{file}}", repl="ghci", version="ghc --version"),
    Lang("scala", "scala", (".scala", ".sc"), "scala {{file}}", repl="scala", version="scala -version"),
    Lang("swift", "swift", (".swift",), "swift {{file}}", build="swiftc {{file}}", repl="swift repl", version="swift --version"),
    Lang("zig", "zig", (".zig",), "zig run {{file}}", build="zig build-exe {{file}}", version="zig version", test="zig test {{file}}"),
    Lang("nim", "nim", (".nim",), "nim compile --run {{file}}", build="nim compile {{file}}", version="nim --version"),
    Lang("dart", "dart", (".dart",), "dart run {{file}}", build="dart compile exe {{file}}", version="dart --version"),
    Lang("clojure", "clojure", (".clj",), "clojure -M {{file}}", repl="clj", version="clojure --version"),
    Lang("groovy", "groovy", (".groovy",), "groovy {{file}}", repl="groovysh", version="groovy --version"),
    Lang("ocaml", "ocaml", (".ml",), "ocaml {{file}}", build="ocamlopt {{file}}", repl="ocaml", version="ocaml -version"),
    Lang("erlang", "erlang", (".erl", ".escript"), "escript {{file}}", build="erlc {{file}}", repl="erl"),
    Lang("crystal", "crystal", (".cr",), "crystal run {{file}}", build="crystal build --release {{file}}", repl="crystal i", version="crystal --version"),
    Lang("dlang", "dlang d", (".d",), "dmd -run {{file}}", build="dmd {{file}}", version="dmd --version"),
    Lang("vlang", "vlang", (".v", ".vsh"), "v run {{file}}", build="v {{file}}", repl="v repl", version="v version", loose=False),
    Lang("fsharp", "f# fsharp", (".fsx",), "dotnet fsi {{file}}", repl="dotnet fsi"),
    Lang("fortran", "fortran", (".f90", ".f95", ".f03", ".f08", ".f"), binary="gfortran {{file}} -o {{out}}", version="gfortran --version"),
    Lang("pascal", "pascal", (".pas",), binary="fpc {{file}} -o{{out}}", version="fpc -iV"),
    Lang("cobol", "cobol", (".cob", ".cbl"), binary="cobc -x {{file}} -o {{out}}", version="cobc --version"),
    Lang("ada", "ada", (".adb",), binary="gnatmake {{file}} -o {{out}}", version="gnatmake --version"),
    Lang("odin", "odin", (".odin",), "odin run {{file}} -file", build="odin build {{file}} -file", version="odin version"),
    Lang("cuda", "cuda", (".cu",), binary="nvcc {{file}} -o {{out}}", version="nvcc --version"),
    Lang("racket", "racket", (".rkt",), "racket {{file}}", build="raco exe {{file}}", repl="racket", version="racket --version"),
    Lang("scheme", "scheme guile", (".scm",), "guile {{file}}", repl="guile", version="guile --version"),
    Lang("lisp", "lisp sbcl", (".lisp", ".lsp"), "sbcl --script {{file}}", repl="sbcl", version="sbcl --version"),
    Lang("prolog", "prolog", (".pro",), "swipl {{file}}", repl="swipl", version="swipl --version"),
    Lang("tcl", "tcl", (".tcl",), "tclsh {{file}}", repl="tclsh"),
    Lang("raku", "raku", (".raku",), "raku {{file}}", repl="raku", version="raku --version"),
    Lang("coffee", "coffeescript", (".coffee",), "coffee {{file}}", build="coffee --compile {{file}}", version="coffee --version"),
    Lang("octave", "octave matlab", (".m",), "octave {{file}}", repl="octave", version="octave --version", loose=False),
    Lang("mojo", "mojo", (".mojo",), "mojo run {{file}}", build="mojo build {{file}}", repl="mojo repl", version="mojo --version"),
    Lang("solidity", "solidity", (".sol",), build="solc --bin --abi {{file}} -o build", version="solc --version"),
    Lang("latex", "latex tex", (".tex",), build="latexmk -pdf {{file}}", version="pdflatex --version"),
    Lang("typst", "typst", (".typ",), build="typst compile {{file}}", version="typst --version", test=""),
    Lang("asm", "assembly nasm", (".asm",), build="nasm -f elf64 {{file}}", version="nasm --version", ps={"build": "nasm -f win64 {{file}}"}),
]

# extra words for prompts of languages that already have hand-written recipes: (id, words, prompt, PowerShell spelling)
MORE_REPLS = [("node", "node javascript", "node", ""), ("ruby", "ruby", "irb", ""), ("php", "php", "php -a", ""),
              ("java", "java jshell", "jshell", ""), ("deno", "deno", "deno repl", ""), ("bash", "bash", "bash", ""),
              ("sqlite", "sqlite", "sqlite3", ""), ("psql", "postgres psql", "psql", ""), ("mysql", "mysql", "mysql -u root -p", ""),
              ("redis", "redis", "redis-cli", ""), ("mongo", "mongodb mongo", "mongosh", ""), ("rails", "rails", "rails console", "")]


def _binary(cmd: str, flavor: str) -> str:
    exe = "{{file:stem}}" + ("" if flavor == "sh" else ".exe")
    c = cmd.replace("{{out}}", exe)
    return {"ps": f"{c}; if ($?) {{ .\\{exe} }}", "cmd": f"{c} && .\\{exe}", "sh": f"{c} && ./{exe}"}[flavor]


# id, words, winget, Linux command (a bare list = apt packages), Homebrew ("--cask x" allowed)
INSTALL = [
    ("julia", "julia", "Julialang.Juliaup", "curl -fsSL https://install.julialang.org | sh", "julia"),
    ("r", "r rlang", "RProject.R", "r-base", "r"),
    ("lua", "lua", "DEVCOM.Lua", "lua5.4", "lua"),
    ("perl", "perl", "StrawberryPerl.StrawberryPerl", "perl", "perl"),
    ("ruby", "ruby", "RubyInstallerTeam.RubyWithDevKit.3.3", "ruby-full", "ruby"),
    ("php", "php", "PHP.PHP.8.3", "php-cli", "php"),
    ("erlang", "erlang", "Erlang.ErlangOTP", "erlang", "erlang"),
    ("zig", "zig", "zig.zig", "sudo snap install zig --classic --beta", "zig"),
    ("swift", "swift", "Swift.Toolchain", "", "swift"),
    ("racket", "racket", "Racket.Racket", "racket", "--cask racket"),
    ("deno", "deno", "DenoLand.Deno", "curl -fsSL https://deno.land/install.sh | sh", "deno"),
    ("bun", "bun", "Oven-sh.Bun", "curl -fsSL https://bun.sh/install | bash", "oven-sh/bun/bun"),
    ("dart", "dart", "Google.DartSDK", "", "dart-lang/dart/dart"),
    ("groovy", "groovy", "Apache.Groovy.4", "groovy", "groovy"),
    ("crystal", "crystal", "CrystalLang.Crystal", "", "crystal"),
    ("gleam", "gleam", "Gleam.Gleam", "", "gleam"),
    ("dmd", "dlang dmd", "Dlang.DMD", "", "dmd"),
    ("sbcl", "sbcl lisp", "SBCL.SBCL", "sbcl", "sbcl"),
    ("typst", "typst", "Typst.Typst", "", "typst"),
    ("just", "just", "Casey.Just", "just", "just"),
    ("vagrant", "vagrant", "Hashicorp.Vagrant", "", "--cask vagrant"),
    ("opentofu", "opentofu tofu", "OpenTofu.Tofu", "", "opentofu"),
    ("k9s", "k9s", "Derailed.k9s", "", "k9s"),
    ("yarn", "yarn", "Yarn.Yarn", "", "yarn"),
    ("pnpm", "pnpm", "pnpm.pnpm", "", "pnpm"),
    ("7zip", "7zip 7z", "7zip.7zip", "p7zip-full", "sevenzip"),
    ("flutter", "flutter", "", "sudo snap install flutter --classic", "--cask flutter"),
    ("kotlin", "kotlin", "", "sudo snap install kotlin --classic", "kotlin"),
    ("elixir", "elixir", "", "elixir", "elixir"),
    ("haskell", "haskell ghc", "", "ghc cabal-install", "ghc cabal-install"),
    ("scala", "scala", "VirtusLab.ScalaCLI", "scala", "scala"),
    ("cmake", "cmake", "Kitware.CMake", "cmake", "cmake"),
    ("ninja", "ninja", "Ninja-build.Ninja", "ninja-build", "ninja"),
    ("llvm", "llvm clang", "LLVM.LLVM", "clang", "llvm"),
    ("make", "make", "GnuWin32.Make", "make", "make"),
    ("terraform", "terraform", "Hashicorp.Terraform", "sudo snap install terraform --classic", "hashicorp/tap/terraform"),
    ("kubectl", "kubectl kubernetes", "Kubernetes.kubectl", "sudo snap install kubectl --classic", "kubectl"),
    ("helm", "helm", "Helm.Helm", "sudo snap install helm --classic", "helm"),
    ("minikube", "minikube", "Kubernetes.minikube", "", "minikube"),
    ("aws", "aws awscli", "Amazon.AWSCLI", "sudo snap install aws-cli --classic", "awscli"),
    ("azure", "azure az", "Microsoft.AzureCLI", "curl -sL https://aka.ms/InstallAzureCLIDeb | sudo bash", "azure-cli"),
    ("gcloud", "gcloud", "Google.CloudSDK", "sudo snap install google-cloud-cli --classic", "--cask gcloud-cli"),
    ("gh", "gh github-cli", "GitHub.cli", "gh", "gh"),
    ("postgres", "postgres postgresql", "PostgreSQL.PostgreSQL.17", "postgresql", "postgresql@17"),
    ("mysql", "mysql", "Oracle.MySQL", "mysql-server", "mysql"),
    ("mongodb", "mongodb mongo", "MongoDB.Server", "", "mongodb/brew/mongodb-community"),
    ("redis", "redis", "", "redis-server", "redis"),
    ("sqlite", "sqlite sqlite3", "SQLite.SQLite", "sqlite3", "sqlite"),
    ("ffmpeg", "ffmpeg", "Gyan.FFmpeg", "ffmpeg", "ffmpeg"),
    ("imagemagick", "imagemagick magick", "ImageMagick.ImageMagick", "imagemagick", "imagemagick"),
    ("pandoc", "pandoc", "JohnMacFarlane.Pandoc", "pandoc", "pandoc"),
    ("latex", "latex miktex texlive", "MiKTeX.MiKTeX", "texlive-latex-recommended latexmk", "--cask mactex-no-gui"),
    ("graphviz", "graphviz", "Graphviz.Graphviz", "graphviz", "graphviz"),
    ("uv", "uv", "astral-sh.uv", "curl -LsSf https://astral.sh/uv/install.sh | sh", "uv"),
    ("jq", "jq", "jqlang.jq", "jq", "jq"),
    ("ripgrep", "ripgrep rg", "BurntSushi.ripgrep.MSVC", "ripgrep", "ripgrep"),
    ("fzf", "fzf", "junegunn.fzf", "fzf", "fzf"),
    ("neovim", "neovim nvim", "Neovim.Neovim", "neovim", "neovim"),
    ("pwsh", "pwsh powershell7", "Microsoft.PowerShell", "sudo snap install powershell --classic", "--cask powershell"),
]


def install_sh(spec: str) -> str | None:
    if not spec:
        return None
    return spec if spec.startswith(("curl ", "sudo ")) else f"sudo apt install -y {spec}"


# id, what people call it, comment, command
SCAFFOLD = [
    ("next", "next.js next nextjs react", "Next.js app", "npx create-next-app@latest {{proj}}"),
    ("vue", "vue vuejs", "Vue app", "npm create vue@latest {{proj}}"),
    ("nuxt", "nuxt", "Nuxt app", "npx nuxi@latest init {{proj}}"),
    ("svelte", "svelte sveltekit", "SvelteKit app", "npx sv create {{proj}}"),
    ("angular", "angular ng", "Angular app", "npx @angular/cli@latest new {{proj}}"),
    ("astro", "astro", "Astro site", "npm create astro@latest {{proj}}"),
    ("solid", "solid solidjs", "SolidJS app", "npm create solid@latest {{proj}}"),
    ("nest", "nest nestjs", "NestJS backend", "npx @nestjs/cli@latest new {{proj}}"),
    ("express", "express", "Express server", "npx express-generator --no-view {{proj}}"),
    ("expo", "expo react-native mobile", "React Native app with Expo", "npx create-expo-app@latest {{proj}}"),
    ("electron", "electron desktop", "Electron desktop app", "npx create-electron-app@latest {{proj}}"),
    ("tauri", "tauri", "Tauri desktop app", "npm create tauri-app@latest {{proj}}"),
    ("docusaurus", "docusaurus docs", "Docusaurus documentation site", "npx create-docusaurus@latest {{proj}} classic"),
    ("django", "django", "Django project", "django-admin startproject {{proj}}"),
    ("uv", "uv", "Python project managed by uv", "uv init {{proj}}"),
    ("poetry", "poetry", "Python project managed by Poetry", "poetry new {{proj}}"),
    ("rails", "rails ruby-on-rails", "Ruby on Rails app", "rails new {{proj}}"),
    ("laravel", "laravel php", "Laravel app", "composer create-project laravel/laravel {{proj}}"),
    ("symfony", "symfony", "Symfony app", "composer create-project symfony/skeleton {{proj}}"),
    ("phoenix", "phoenix elixir-web", "Phoenix web app", "mix phx.new {{proj}}"),
    ("elixir", "elixir mix", "Elixir project", "mix new {{proj}}"),
    ("flutter", "flutter", "Flutter app", "flutter create {{proj}}"),
    ("dart", "dart", "Dart command-line app", "dart create {{proj}}"),
    ("webapi", "asp.net aspnet webapi c#", "ASP.NET Core web API", "dotnet new webapi -n {{proj}}"),
    ("blazor", "blazor", "Blazor web app", "dotnet new blazor -n {{proj}}"),
    ("stack", "haskell stack", "Haskell project with Stack", "stack new {{proj}}"),
    ("sbt", "scala sbt", "Scala 3 project", "sbt new scala/scala3.g8 --name={{proj}}"),
    ("lein", "clojure leiningen", "Clojure app", "lein new app {{proj}}"),
    ("crystal", "crystal", "Crystal app", "crystal init app {{proj}}"),
    ("nimble", "nim nimble", "Nim project", "nimble init {{proj}}"),
    ("gleam", "gleam", "Gleam project", "gleam new {{proj}}"),
    ("dub", "dlang dub", "D project", "dub init {{proj}}"),
    ("zig", "zig", "Zig project in this folder", "zig init"),
    ("swift", "swift", "Swift command-line package in this folder", "swift package init --type executable"),
    ("deno", "deno", "Deno project", "deno init {{proj}}"),
    ("bun", "bun", "Bun project in this folder", "bun init"),
    ("cargo_lib", "rust-library crate", "Rust library", "cargo new --lib {{proj}}"),
    ("hugo", "hugo", "Hugo site", "hugo new site {{proj}}"),
    ("jekyll", "jekyll", "Jekyll site", "jekyll new {{proj}}"),
    ("mkdocs", "mkdocs", "MkDocs documentation site", "mkdocs new {{proj}}"),
    ("helm", "helm-chart helm", "Helm chart", "helm create {{proj}}"),
    ("foundry", "foundry forge", "Foundry smart-contract project", "forge init {{proj}}"),
    ("hardhat", "hardhat", "Hardhat project in this folder", "npx hardhat init"),
    ("platformio", "platformio esp32", "PlatformIO project in this folder", "pio project init"),
]


def add_recipes(E):
    """Turn the tables above into ordinary recipes (called once, by kb.py)."""
    def all_(cmd):
        return {"cmd": cmd, "ps": cmd, "sh": cmd}

    def both(lang, key):
        base = getattr(lang, key)
        return {"cmd": lang.ps.get(key, base) if key == "build" else base, "ps": lang.ps.get(key, base), "sh": base}

    for g in LANGS:
        w = g.words.split()
        n, label = w[0], {"r": "R", "ocaml": "OCaml", "asm": "assembly"}.get(w[0], w[0].capitalize())
        if g.run or g.binary:
            intents = [f"run {n} file", f"run my {n} program", f"execute {n} script", f"compile and run {n}"] + [f"run {x} file" for x in w[1:]]
            E(f"{g.id}_run", intents, f"Compile {{{{file}}}} ({label}), then run it" if g.binary else f"Run {{{{file}}}} with {label}", tags=n,
              **(all_(g.run) if g.run else {f: _binary(g.binary, f) for f in ("cmd", "ps", "sh")}))
        if g.build:
            E(f"{g.id}_build", [f"compile {n} file", f"build {n} program", f"{g.build.split()[0]} compile"] +
              ([f"make a pdf from {n}", f"{n} to pdf"] if g.id in ("latex", "typst") else []),
              f"Compile {{{{file}}}} ({label})", tags=n, **both(g, "build"))
        if g.test:
            E(f"{g.id}_test", [f"test {n} file", f"run {n} tests"], f"Run the tests in {{{{file}}}}", tags=n, **all_(g.test))
        if g.repl:
            E(f"{g.id}_repl", [f"open {n} shell", f"{n} repl", f"interactive {n}", f"start {n} prompt"], f"Open an interactive {label} prompt",
              tags=n, **both(g, "repl"))
        if g.version:
            E(f"{g.id}_ver", [f"{n} version", f"check {n} version", f"is {n} installed"] + [f"{x} version" for x in w[1:]],
              f"Show the installed {label} version", tags=n, **all_(g.version))
    for i, words, cmd, ps in MORE_REPLS:
        w = words.split()
        E(f"{i}_repl", [f"open {w[0]} shell", f"{w[0]} repl", f"interactive {w[0]}", f"{w[0]} console"], f"Open an interactive {w[0]} prompt",
          tags=words, cmd=cmd, ps=ps or cmd, sh=cmd)
    for i, words, win, sh, _ in INSTALL:
        w = words.split()
        lin = install_sh(sh)
        E(f"install_{i}", [f"install {x}" for x in w] + [f"set up {w[0]} on this pc", f"download {w[0]}"], f"Install {w[0]} with the system package manager",
          tags="install", **{**({"cmd": f"winget install {win}", "ps": f"winget install {win}"} if win else {}), **({"sh": lin} if lin else {})})
    for i, words, what, cmd in SCAFFOLD:
        w = [x.replace("-", " ") for x in words.split()]
        E(f"new_{i}", [f"new {w[0]} project", f"create a {w[0]} app", f"start a new {w[0]} project"] + [f"new {x} app" for x in w[1:]],
          f"Create a new {what}" + (" called {{proj}}" if "{{proj}}" in cmd else ""), tags="new " + words,
          rx=[r"(?:called|named)\s+(?P<proj>[\w.\-]+)"], **all_(cmd))


def runner_ext() -> list[tuple[str, tuple[str, ...]]]:
    """(pattern of a command template, file types it works on) for slots.RUNNER_EXT."""
    out = []
    for g in LANGS:
        for t in {g.run, g.binary, g.build, g.test, *g.ps.values()} - {""}:
            if "{{file" in t:
                out.append((r"^" + re.escape(t.split("{{file")[0].strip()) + r"\s+\{\{file", g.exts))
    return out


ALL_EXTS = {x.lstrip(".") for g in LANGS for x in g.exts}


def ext_tools() -> dict[str, str]:
    out = {}
    for g in LANGS:
        heads = {re.escape(t.split()[0]) for t in (g.run, g.binary, g.build) if t}
        for x in g.exts:
            out[x.lstrip(".")] = r"^(?:" + "|".join(sorted(heads)) + r")\b"
    return out


# ------------------------------------------------------------------ projects

RUN = "run it, start the program, run the app, run the project"
SERVE = "run it, start the server, start the app, start the dev server, run the project locally"
BUILD = "build the project, compile it, build it"
TEST = "run the tests, test the project, test it"
DEPS = "install dependencies, install packages, set up the project, get the dependencies"
LINT = "lint the code, check the code for problems"
FMT = "format the code"
REPL = "open an interactive shell, open a console, repl"
PLAN = "preview the changes, what would change, dry run, plan the infrastructure"
UP = "apply the changes, create the infrastructure, deploy it"
DOWN = "destroy the infrastructure, tear it down, delete everything it created"
DEPLOY = "deploy it, deploy the project, publish it, ship it"

# (kind, label, files that give it away, [(command, comment, "ways, to, say, it")])
# a file name may hold * and may be a path (bin/rails); command None = nothing for that shell
PROJECTS = [
    # ---- web frameworks and languages
    ("rails", "Ruby on Rails", ["bin/rails"], [
        ("bundle exec rails server", "Start the Rails server", SERVE), ("bundle exec rails console", "Open the Rails console", REPL),
        ("bundle exec rails db:migrate", "Run the database migrations", "migrate the database, run migrations"),
        ("bundle exec rails db:seed", "Fill the database with seed data", "seed the database"),
        ("bundle exec rails routes", "List the routes", "show routes, list urls"), ("bundle exec rails test", "Run the tests", TEST)]),
    ("ruby", "Ruby", ["Gemfile"], [("bundle install", "Install the gems", DEPS)]),
    ("rspec", "RSpec", ["spec/spec_helper.rb", ".rspec"], [("bundle exec rspec", "Run the specs", TEST + ", run rspec")]),
    ("laravel", "Laravel", ["artisan"], [
        ("php artisan serve", "Start the Laravel server", SERVE), ("php artisan migrate", "Run the database migrations", "migrate the database, run migrations"),
        ("php artisan test", "Run the tests", TEST), ("php artisan tinker", "Open an interactive Laravel shell", REPL),
        ("php artisan route:list", "List the routes", "show routes, list urls"), ("php artisan optimize:clear", "Clear the cached config, routes and views", "clear the cache"),
        ("php artisan queue:work", "Process queued jobs", "run the queue worker, process jobs"), ("php artisan db:seed", "Fill the database with seed data", "seed the database")]),
    ("symfony", "Symfony", ["bin/console"], [
        ("php bin/console cache:clear", "Clear the Symfony cache", "clear the cache"), ("symfony server:start", "Start the Symfony server", SERVE),
        ("php bin/console doctrine:migrations:migrate", "Run the database migrations", "migrate the database, run migrations"),
        ("php bin/console debug:router", "List the routes", "show routes, list urls")]),
    ("php", "PHP", ["composer.json"], [("composer install", "Install the Composer dependencies", DEPS)]),
    ("phpunit", "PHPUnit", ["phpunit.xml", "phpunit.xml.dist"], [("php vendor/bin/phpunit", "Run the tests", TEST + ", run phpunit")]),
    ("elixir", "Elixir", ["mix.exs"], [
        ("mix deps.get", "Fetch the dependencies", DEPS), ("mix compile", "Compile the project", BUILD), ("mix test", "Run the tests", TEST),
        ("mix format", "Format the code", FMT), ({"ps": "iex.bat -S mix", "*": "iex -S mix"}, "Open a prompt with the project loaded", REPL)]),
    ("haskell", "Haskell (Stack)", ["stack.yaml"], [("stack run", "Build and run", RUN), ("stack build", "Build the project", BUILD),
                                                    ("stack test", "Run the tests", TEST), ("stack ghci", "Open GHCi with the project loaded", REPL)]),
    ("haskell", "Haskell (Cabal)", ["*.cabal", "cabal.project"], [
        ("cabal run", "Build and run", RUN), ("cabal build", "Build the project", BUILD), ("cabal test", "Run the tests", TEST),
        ("cabal repl", "Open GHCi with the project loaded", REPL), ("cabal update", "Refresh the package list", "update the package list")]),
    ("scala", "Scala (sbt)", ["build.sbt"], [("sbt run", "Build and run", RUN), ("sbt compile", "Compile the project", BUILD), ("sbt test", "Run the tests", TEST),
                                             ("sbt console", "Open a Scala prompt with the project loaded", REPL), ("sbt package", "Build the jar", "make a jar, package it")]),
    ("zig", "Zig", ["build.zig"], [("zig build run", "Build and run", RUN), ("zig build", "Build the project", BUILD), ("zig build test", "Run the tests", TEST)]),
    ("swift", "Swift package", ["Package.swift"], [("swift run", "Build and run", RUN), ("swift build", "Build the package", BUILD),
                                                  ("swift test", "Run the tests", TEST), ("swift package resolve", "Fetch the dependencies", DEPS)]),
    ("ios", "CocoaPods", ["Podfile"], [("pod install", "Install the CocoaPods dependencies", DEPS + ", install pods")]),
    ("clojure", "Clojure (Leiningen)", ["project.clj"], [("lein run", "Run the program", RUN), ("lein test", "Run the tests", TEST),
                                                         ("lein repl", "Open a prompt with the project loaded", REPL), ("lein uberjar", "Build one runnable jar", BUILD),
                                                         ("lein deps", "Fetch the dependencies", DEPS)]),
    ("clojure", "Clojure (deps.edn)", ["deps.edn"], [("clj", "Open a prompt with the project loaded", REPL), ("clojure -P", "Fetch the dependencies", DEPS)]),
    ("erlang", "Erlang (rebar3)", ["rebar.config"], [("rebar3 compile", "Compile the project", BUILD), ("rebar3 eunit", "Run the tests", TEST),
                                                     ("rebar3 shell", "Open a prompt with the project loaded", REPL + ", run it")]),
    ("ocaml", "OCaml (dune)", ["dune-project"], [("dune build", "Build the project", BUILD), ("dune test", "Run the tests", TEST),
                                                 ("dune utop", "Open a prompt with the project loaded", REPL), ("dune fmt", "Format the code", FMT)]),
    ("crystal", "Crystal", ["shard.yml"], [("shards install", "Install the shards", DEPS), ("shards build", "Build the project", BUILD), ("crystal spec", "Run the specs", TEST)]),
    ("nim", "Nim", ["*.nimble"], [("nimble run", "Build and run", RUN), ("nimble build", "Build the project", BUILD), ("nimble test", "Run the tests", TEST),
                                  ("nimble install --depsOnly", "Install the dependencies", DEPS)]),
    ("dlang", "D (dub)", ["dub.json", "dub.sdl"], [("dub run", "Build and run", RUN), ("dub build", "Build the project", BUILD), ("dub test", "Run the tests", TEST)]),
    ("vlang", "V", ["v.mod"], [("v run .", "Build and run", RUN), ("v .", "Build the project", BUILD), ("v test .", "Run the tests", TEST)]),
    ("gleam", "Gleam", ["gleam.toml"], [("gleam run", "Build and run", RUN), ("gleam build", "Build the project", BUILD), ("gleam test", "Run the tests", TEST),
                                        ("gleam deps download", "Fetch the dependencies", DEPS), ("gleam format", "Format the code", FMT)]),
    ("julia", "Julia project", ["Project.toml"], [
        ('julia --project=. -e "using Pkg; Pkg.instantiate()"', "Install the project's packages", DEPS), ('julia --project=. -e "using Pkg; Pkg.test()"', "Run the tests", TEST),
        ("julia --project=.", "Open Julia with this project active", REPL)]),
    ("rlang", "R (renv)", ["renv.lock"], [('Rscript -e "renv::restore()"', "Install the packages from renv.lock", DEPS)]),
    ("rlang", "R package", ["DESCRIPTION"], [('Rscript -e "devtools::test()"', "Run the tests", TEST), ('Rscript -e "devtools::check()"', "Check the package", "check the package, r cmd check"),
                                             ('Rscript -e "devtools::document()"', "Rebuild the documentation", "build the docs")]),
    ("perl", "Perl", ["cpanfile"], [("cpanm --installdeps .", "Install the dependencies", DEPS), ("prove -l", "Run the tests", TEST)]),
    ("perl", "Perl (Makefile.PL)", ["Makefile.PL"], [("perl Makefile.PL", "Generate the Makefile", "configure the project"), ("prove -b t", "Run the tests", TEST)]),
    ("lua", "LÖVE game", ["conf.lua"], [("love .", "Run the LÖVE game", RUN + ", play the game")]),
    ("lua", "LuaRocks", ["*.rockspec"], [("luarocks make", "Build and install this rock", BUILD)]),
    # ---- python tooling
    ("uv", "uv", ["uv.lock"], [("uv sync", "Install everything from uv.lock", DEPS), ("uv run pytest", "Run the tests", TEST), ("uv lock --upgrade", "Upgrade the locked versions", "update the dependencies")]),
    ("poetry", "Poetry", ["poetry.lock"], [("poetry install", "Install the dependencies", DEPS), ("poetry run pytest", "Run the tests", TEST),
                                           ("poetry update", "Upgrade the dependencies", "update the dependencies"), ("poetry build", "Build the package", BUILD)]),
    ("pdm", "PDM", ["pdm.lock"], [("pdm install", "Install the dependencies", DEPS), ("pdm run pytest", "Run the tests", TEST)]),
    ("pipenv", "Pipenv", ["Pipfile"], [("pipenv install --dev", "Install the dependencies", DEPS), ("pipenv shell", "Open a shell inside the environment", "activate the environment, " + REPL)]),
    ("conda", "conda environment", ["environment.yml", "environment.yaml"], [
        ("conda env create -f {file}", "Create the conda environment", DEPS + ", create the environment"), ("conda env update -f {file} --prune", "Bring the environment up to date", "update the environment")]),
    ("tox", "tox", ["tox.ini"], [("tox", "Run the tests in every environment", TEST + ", run tox")]),
    ("nox", "nox", ["noxfile.py"], [("nox", "Run the nox sessions", TEST + ", run nox")]),
    ("precommit", "pre-commit", [".pre-commit-config.yaml"], [("pre-commit run --all-files", "Run every pre-commit check", LINT + ", run pre-commit, run the hooks"),
                                                             ("pre-commit install", "Run the checks on every commit", "install the git hooks, set up pre-commit")]),
    ("alembic", "Alembic", ["alembic.ini"], [("alembic upgrade head", "Apply the database migrations", "migrate the database, run migrations"),
                                             ("alembic downgrade -1", "Undo the last migration", "undo the last migration, rollback the database")]),
    ("mkdocs", "MkDocs", ["mkdocs.yml", "mkdocs.yaml"], [("mkdocs serve", "Preview the docs locally", "preview the docs, serve the docs, " + SERVE), ("mkdocs build", "Build the docs", "build the docs")]),
    ("dvc", "DVC", ["dvc.yaml"], [("dvc repro", "Run the pipeline stages that changed", "run the pipeline, reproduce the experiment"), ("dvc pull", "Download the tracked data", "get the data, download the dataset")]),
    ("dbt", "dbt", ["dbt_project.yml"], [("dbt run", "Build the models", RUN + ", build the models"), ("dbt test", "Test the models", TEST), ("dbt deps", "Install the packages", DEPS),
                                         ("dbt docs serve", "Open the documentation", "open the docs, show the docs")]),
    ("snakemake", "Snakemake", ["Snakefile"], [("snakemake --cores all", "Run the workflow", RUN + ", run the pipeline"), ("snakemake -n", "Show what would run", "dry run, what would run")]),
    ("scrapy", "Scrapy", ["scrapy.cfg"], [("scrapy list", "List the spiders", "list spiders")]),
    # ---- javascript tooling
    ("deno", "Deno", ["deno.json", "deno.jsonc"], [("deno test", "Run the tests", TEST), ("deno fmt", "Format the code", FMT), ("deno lint", "Lint the code", LINT)]),
    ("angular", "Angular", ["angular.json"], [("npx ng serve --open", "Start the dev server and open the browser", SERVE), ("npx ng build", "Production build", BUILD), ("npx ng test", "Run the tests", TEST)]),
    ("nx", "Nx", ["nx.json"], [("npx nx run-many -t build", "Build every project", BUILD + ", build everything"), ("npx nx affected -t test", "Test what your changes affect", "test affected, test only what changed"),
                               ("npx nx graph", "Show how the projects depend on each other", "show the dependency graph")]),
    ("turbo", "Turborepo", ["turbo.json"], [("npx turbo run build", "Build every package", BUILD + ", build everything"), ("npx turbo run dev", "Start every package in dev mode", SERVE), ("npx turbo run test", "Test every package", TEST)]),
    ("prisma", "Prisma", ["prisma/schema.prisma"], [("npx prisma migrate dev", "Create and apply a migration", "migrate the database, run migrations"), ("npx prisma studio", "Browse the database", "open the database, browse the data"),
                                                    ("npx prisma generate", "Regenerate the client", "generate the prisma client")]),
    ("playwright", "Playwright", ["playwright.config.ts", "playwright.config.js"], [("npx playwright test", "Run the browser tests", "run the browser tests, run e2e tests, run playwright"), ("npx playwright test --ui", "Run the browser tests with a window to watch them", "debug the browser tests")]),
    ("cypress", "Cypress", ["cypress.config.ts", "cypress.config.js"], [("npx cypress run", "Run the browser tests", "run the browser tests, run e2e tests"), ("npx cypress open", "Open Cypress", "open cypress")]),
    ("storybook", "Storybook", [".storybook"], [("npx storybook dev -p 6006", "Start Storybook", "open storybook, show the components")]),
    ("gatsby", "Gatsby", ["gatsby-config.js", "gatsby-config.ts"], [("npx gatsby develop", "Start the dev server", SERVE), ("npx gatsby build", "Production build", BUILD)]),
    ("eleventy", "Eleventy", [".eleventy.js", "eleventy.config.js"], [("npx @11ty/eleventy --serve", "Preview the site", SERVE), ("npx @11ty/eleventy", "Build the site", BUILD)]),
    # ---- cloud and infrastructure
    ("terraform", "Terraform", ["*.tf"], [
        ("terraform init", "Download the providers and modules", DEPS + ", initialise terraform"), ("terraform plan", "Show what would change", PLAN + ", run it"), ("terraform apply", "Apply the changes", UP),
        ("terraform validate", "Check the configuration", "check the config, validate it, " + LINT), ("terraform fmt -recursive", "Format the files", FMT), ("terraform destroy", "Delete everything this configuration created", DOWN),
        ("terraform output", "Show the outputs", "show the outputs"), ("terraform state list", "List what Terraform manages", "list the resources")]),
    ("terragrunt", "Terragrunt", ["terragrunt.hcl"], [("terragrunt plan", "Show what would change", PLAN), ("terragrunt apply", "Apply the changes", UP)]),
    ("pulumi", "Pulumi", ["Pulumi.yaml"], [("pulumi preview", "Show what would change", PLAN), ("pulumi up", "Apply the changes", UP), ("pulumi destroy", "Delete everything it created", DOWN)]),
    ("cdk", "AWS CDK", ["cdk.json"], [("npx cdk diff", "Show what would change", PLAN), ("npx cdk deploy", "Deploy the stack", UP), ("npx cdk synth", "Print the CloudFormation template", "show the template"), ("npx cdk destroy", "Delete the stack", DOWN)]),
    ("sam", "AWS SAM", ["samconfig.toml"], [("sam build", "Build the functions", BUILD), ("sam local start-api", "Run the API locally", SERVE), ("sam deploy", "Deploy it", DEPLOY)]),
    ("serverless", "Serverless", ["serverless.yml", "serverless.yaml"], [("npx serverless deploy", "Deploy the service", DEPLOY), ("npx serverless offline", "Run it locally", SERVE)]),
    ("ansible", "Ansible", ["site.yml", "playbook.yml", "playbook.yaml"], [("ansible-playbook {file}", "Run the playbook", RUN + ", run the playbook, " + DEPLOY), ("ansible-playbook {file} --check --diff", "Show what would change", PLAN)]),
    ("helm", "Helm chart", ["Chart.yaml"], [("helm lint .", "Check the chart", LINT), ("helm template .", "Print the manifests it makes", "show the manifests, render the chart, " + PLAN), ("helm upgrade --install {folder} .", "Install or update this chart", DEPLOY + ", install the chart"),
                                            ("helm dependency update .", "Fetch the charts it depends on", DEPS)]),
    ("kustomize", "Kustomize", ["kustomization.yaml", "kustomization.yml"], [("kubectl apply -k .", "Apply to the cluster", DEPLOY + ", apply it"), ("kubectl diff -k .", "Show what would change", PLAN), ("kubectl kustomize .", "Print the manifests", "show the manifests")]),
    ("skaffold", "Skaffold", ["skaffold.yaml"], [("skaffold dev", "Build, deploy and watch", SERVE), ("skaffold run", "Build and deploy once", DEPLOY)]),
    ("tilt", "Tilt", ["Tiltfile"], [("tilt up", "Start the dev environment", SERVE), ("tilt down", "Stop the dev environment", "stop everything, bring it down")]),
    ("vagrant", "Vagrant", ["Vagrantfile"], [("vagrant up", "Start the virtual machine", RUN + ", start the vm"), ("vagrant ssh", "Log in to the virtual machine", "connect to the vm, ssh into it"), ("vagrant halt", "Shut the virtual machine down", "stop the vm"),
                                             ("vagrant destroy", "Delete the virtual machine", "delete the vm, " + DOWN)]),
    ("packer", "Packer", ["*.pkr.hcl"], [("packer init .", "Download the plugins", DEPS), ("packer validate .", "Check the template", LINT), ("packer build .", "Build the image", BUILD)]),
    ("wrangler", "Cloudflare Workers", ["wrangler.toml", "wrangler.jsonc", "wrangler.json"], [("npx wrangler dev", "Run the worker locally", SERVE), ("npx wrangler deploy", "Deploy the worker", DEPLOY), ("npx wrangler tail", "Follow the live logs", "show logs, tail logs")]),
    ("firebase", "Firebase", ["firebase.json"], [("firebase emulators:start", "Run Firebase locally", SERVE), ("firebase deploy", "Deploy to Firebase", DEPLOY)]),
    ("netlify", "Netlify", ["netlify.toml"], [("npx netlify dev", "Run the site locally", SERVE), ("npx netlify deploy --prod", "Deploy to production", DEPLOY)]),
    ("vercel", "Vercel", ["vercel.json"], [("npx vercel dev", "Run it locally", SERVE), ("npx vercel --prod", "Deploy to production", DEPLOY)]),
    ("fly", "Fly.io", ["fly.toml"], [("fly deploy", "Deploy to Fly.io", DEPLOY), ("fly logs", "Follow the logs", "show logs, tail logs"), ("fly status", "Show what is running", "is it running, status")]),
    ("heroku", "Heroku", ["Procfile"], [("heroku local", "Run the Procfile locally", SERVE), ("git push heroku main", "Deploy to Heroku", DEPLOY), ("heroku logs --tail", "Follow the logs", "show logs, tail logs")]),
    ("supabase", "Supabase", ["supabase/config.toml"], [("npx supabase start", "Start Supabase locally", "start the database, start supabase"), ("npx supabase db push", "Push the migrations", "migrate the database, run migrations")]),
    ("nix", "Nix flake", ["flake.nix"], [("nix develop", "Enter the dev environment", "enter the environment, " + DEPS), ("nix build", "Build it", BUILD), ("nix run", "Run it", RUN), ("nix flake update", "Update the pinned versions", "update the dependencies")]),
    ("direnv", "direnv", [".envrc"], [("direnv allow", "Trust this folder's .envrc", "allow the environment, load the environment variables")]),
    # ---- build systems
    ("meson", "Meson", ["meson.build"], [("meson setup build", "Configure into ./build", "configure the project, set up the build"), ("meson compile -C build", "Build it", BUILD), ("meson test -C build", "Run the tests", TEST)]),
    ("bazel", "Bazel", ["MODULE.bazel", "WORKSPACE", "WORKSPACE.bazel"], [("bazel build //...", "Build everything", BUILD + ", build everything"), ("bazel test //...", "Run every test", TEST), ("bazel clean", "Remove the build output", "clean the build")]),
    ("scons", "SCons", ["SConstruct"], [("scons", "Build it", BUILD), ("scons -c", "Remove the build output", "clean the build")]),
    ("xmake", "xmake", ["xmake.lua"], [("xmake", "Build it", BUILD), ("xmake run", "Run it", RUN)]),
    ("conan", "Conan", ["conanfile.txt", "conanfile.py"], [("conan install . --build=missing", "Install the C/C++ dependencies", DEPS)]),
    ("vcpkg", "vcpkg", ["vcpkg.json"], [("vcpkg install", "Install the C/C++ dependencies", DEPS)]),
    ("autotools", "configure script", ["configure"], [({"sh": "./configure && make"}, "Configure and build", BUILD), ({"sh": "sudo make install"}, "Install it on this system", "install it")]),
    ("ant", "Ant", ["build.xml"], [("ant", "Build with Ant", BUILD), ("ant clean", "Remove the build output", "clean the build")]),
    ("buf", "Buf", ["buf.yaml"], [("buf generate", "Generate code from the .proto files", "generate the code, compile the proto files"), ("buf lint", "Lint the .proto files", LINT)]),
    ("earthly", "Earthly", ["Earthfile"], [("earthly ls", "List the targets", "list the targets, what can I build")]),
    ("goreleaser", "GoReleaser", [".goreleaser.yml", ".goreleaser.yaml"], [("goreleaser release --snapshot --clean", "Build a test release", "build a release, make a release")]),
    ("wails", "Wails", ["wails.json"], [("wails dev", "Run the desktop app with live reload", RUN), ("wails build", "Build the desktop app", BUILD)]),
    ("tauri", "Tauri", ["src-tauri/tauri.conf.json"], [("npx tauri dev", "Run the desktop app with live reload", RUN), ("npx tauri build", "Build the installer", "build the installer, build the desktop app")]),
    ("trunk", "Trunk", ["Trunk.toml"], [("trunk serve", "Serve the web app with live reload", SERVE), ("trunk build --release", "Production build", BUILD)]),
    # ---- devices, games, chains
    ("platformio", "PlatformIO", ["platformio.ini"], [("pio run", "Build the firmware", BUILD), ("pio run -t upload", "Build and flash the board", "upload to the board, flash it, " + DEPLOY), ("pio device monitor", "Open the serial monitor", "serial monitor, watch the output"), ("pio test", "Run the tests", TEST)]),
    ("arduino", "Arduino sketch", ["*.ino"], [("arduino-cli compile --fqbn arduino:avr:uno .", "Compile the sketch for an Uno", BUILD), ("arduino-cli board list", "List the connected boards", "which board is connected, list boards")]),
    ("espidf", "ESP-IDF", ["sdkconfig", "sdkconfig.defaults"], [("idf.py build", "Build the firmware", BUILD), ("idf.py flash monitor", "Flash the board and watch its output", "flash it, upload to the board, run it")]),
    ("godot", "Godot game", ["project.godot"], [("godot --path .", "Run the game", RUN + ", play the game"), ("godot --path . --editor", "Open the project in the editor", "open the editor")]),
    ("foundry", "Foundry", ["foundry.toml"], [("forge build", "Compile the contracts", BUILD), ("forge test", "Run the tests", TEST), ("forge fmt", "Format the code", FMT), ("anvil", "Start a local chain", "start a local blockchain, run a local node")]),
    ("hardhat", "Hardhat", ["hardhat.config.js", "hardhat.config.ts", "hardhat.config.cjs"], [("npx hardhat compile", "Compile the contracts", BUILD), ("npx hardhat test", "Run the tests", TEST), ("npx hardhat node", "Start a local chain", "start a local blockchain, run a local node")]),
    ("anchor", "Anchor", ["Anchor.toml"], [("anchor build", "Build the program", BUILD), ("anchor test", "Run the tests", TEST), ("anchor deploy", "Deploy the program", DEPLOY)]),
    # ---- documents and sites
    ("hugo", "Hugo", ["hugo.toml", "hugo.yaml", "hugo.json"], [("hugo server", "Preview the site", SERVE), ("hugo", "Build the site", BUILD)]),
    ("jekyll", "Jekyll", ["_config.yml"], [("bundle exec jekyll serve", "Preview the site", SERVE), ("bundle exec jekyll build", "Build the site", BUILD)]),
    ("mdbook", "mdBook", ["book.toml"], [("mdbook serve --open", "Preview the book", SERVE), ("mdbook build", "Build the book", BUILD)]),
    ("quarto", "Quarto", ["_quarto.yml"], [("quarto preview", "Preview the document", SERVE), ("quarto render", "Render the document", BUILD)]),
]

TASKFILES = ("Taskfile.yml", "Taskfile.yaml", "mise.toml", ".mise.toml", "Rakefile", "deno.json", "deno.jsonc", "composer.json", "Earthfile")

# every file name (without wildcards) whose change should make Jinni look at the folder again
MARKER_FILES = tuple(dict.fromkeys([m for _, _, ms, _ in PROJECTS for m in ms if "*" not in m] + list(TASKFILES)))


def matches(root: str, names: list[str], marks: list[str]) -> str | None:
    """The file that shows this is that kind of project."""
    have = set(names)
    for m in marks:
        if "/" in m:
            if m.split("/")[0] in have and os.path.exists(os.path.join(root, *m.split("/"))):
                return m
        elif "*" in m:
            hit = next((n for n in names if fnmatch.fnmatch(n, m) and os.path.isfile(os.path.join(root, n))), None)
            if hit:
                return hit
        elif m in have:
            return m
    return None


def tasks(fname: str, text: str) -> list[tuple[str, str, str]]:
    """Named tasks in a task file -> [(command, name, what it runs)]. Only plain names go on a command line."""
    out = []
    if fname.startswith("Taskfile"):
        m = re.search(r"^tasks:\s*\n((?:[ \t]+.*\n?|\s*\n)*)", text, re.M)
        body = m.group(1) if m else ""
        ind = re.match(r"\s*?([ \t]+)\S", body)
        if ind:
            out = [(f"task {t}", t, "") for t in re.findall(rf"^{ind.group(1)}['\"]?([\w:.-]+)['\"]?:", body, re.M)]
    elif fname.endswith("mise.toml"):
        names = re.findall(r"^\[tasks\.\"?([\w:.-]+)\"?\]", text, re.M)
        m = re.search(r"^\[tasks\]\s*\n((?:[^\[\n].*\n?|\n)*)", text, re.M)
        names += re.findall(r"^\"?([\w:.-]+)\"?\s*=", m.group(1), re.M) if m else []
        out = [("mise install", "install the tools", "")] + [(f"mise run {t}", t, "") for t in names]
    elif fname == "Rakefile":
        out = [(f"rake {t}", t, "") for t in re.findall(r"^\s*task\s*\(?\s*:?[\"']?(\w+)", text, re.M)]
    elif fname == "Earthfile":
        out = [(f"earthly +{t}", t, "") for t in re.findall(r"^([a-z][\w.-]*):\s*$", text, re.M)]
    elif fname.startswith("deno.json") or fname == "composer.json":
        try:
            d = json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))
            d = d.get("tasks" if fname.startswith("deno") else "scripts") or {}
        except (ValueError, AttributeError):
            d = {}
        pre = "deno task" if fname.startswith("deno") else "composer run"
        skip = re.compile(r"^(?:pre|post)-")  # composer's hooks run by themselves
        out = [(f"{pre} {t}", t, str(b)[:120]) for t, b in d.items() if not skip.match(t)]
    return [(c, t, b) for c, t, b in out if re.fullmatch(r"[\w][\w:.-]*(?: [\w ]+)?", t)][:15]
