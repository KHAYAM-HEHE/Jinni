"""Every stack: what you'd say, in that stack's folder -> the right command.

    python tests/test_stacks.py            all requests, as if every tool were installed
    python tests/test_stacks.py part=1/3   one third of them (for running side by side)
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["JINNI_HOME"] = tempfile.mkdtemp(prefix="jinni_home_")
os.environ["JINNI_PLATFORM"] = "linux"

from jinni.shell import Shell  # noqa: E402

# (files in the folder, request, pattern the first suggestion must match completely, shell - PowerShell unless given)
RUN = [  # languages: run a file
    (["fib.jl"], "run fib.jl", r"julia fib\.jl"), (["fib.jl"], "run it", r"julia fib\.jl"),
    (["plot.R"], "run plot.R", r"Rscript plot\.R"), (["plot.R"], "run my r program", r"Rscript plot\.R"),
    (["a.lua"], "run a.lua", r"lua a\.lua"), (["a.pl"], "run a.pl", r"perl a\.pl"), (["a.exs"], "run a.exs", r"elixir a\.exs"),
    (["Main.hs"], "run Main.hs", r"runghc Main\.hs"), (["Main.hs"], "compile haskell", r"ghc Main\.hs"),
    (["a.scala"], "run a.scala", r"scala a\.scala"), (["a.swift"], "run a.swift", r"swift a\.swift"),
    (["main.zig"], "run main.zig", r"zig run main\.zig"), (["a.nim"], "run a.nim", r"nim compile --run a\.nim"),
    (["a.dart"], "run a.dart", r"dart run a\.dart"), (["a.clj"], "run a.clj", r"clojure -M a\.clj"),
    (["a.ml"], "run a.ml", r"ocaml a\.ml"), (["a.cr"], "run a.cr", r"crystal run a\.cr"),
    (["sim.f90"], "compile and run sim.f90", r"gfortran sim\.f90 -o sim\.exe; if \(\$\?\) \{ \.\\sim\.exe \}"),
    (["sim.f90"], "compile and run sim.f90", r"gfortran sim\.f90 -o sim && \./sim", "sh"),
    (["a.pas"], "run a.pas", r"fpc a\.pas -oa\.exe; .*"), (["a.cob"], "run a.cob", r"cobc -x a\.cob -o a\.exe; .*"),
    (["a.rkt"], "run a.rkt", r"racket a\.rkt"), (["a.lisp"], "run a.lisp", r"sbcl --script a\.lisp"),
    (["a.groovy"], "run a.groovy", r"groovy a\.groovy"), (["a.fsx"], "run a.fsx", r"dotnet fsi a\.fsx"),
    (["paper.tex"], "compile paper.tex", r"latexmk -pdf paper\.tex"), (["paper.tex"], "make a pdf from latex", r"latexmk -pdf paper\.tex"),
    (["Token.sol"], "compile Token.sol", r"solc .*Token\.sol.*"), ([], "open julia repl", r"julia"), ([], "r version", r"Rscript --version"),
    ([], "haskell version", r"ghc --version"), ([], "open a python shell", r"python.*"), ([], "elixir repl", r"iex\.bat"), ([], "elixir repl", r"iex", "sh"),
    ([], "install julia", r"winget install Julialang\.Juliaup"), ([], "install terraform", r"winget install Hashicorp\.Terraform"),
    ([], "install ffmpeg", r"winget install Gyan\.FFmpeg"), ([], "install postgres", r"winget install PostgreSQL\.PostgreSQL\.17"),
    ([], "install deno", r"winget install DenoLand\.Deno"),
]
NEW = [  # start a project
    ([], "new nextjs app called shop", r"npx create-next-app@latest shop"), ([], "create a vue app called web", r"npm create vue@latest web"),
    ([], "new django project called blog", r"django-admin startproject blog"), ([], "create a rails app named store", r"rails new store"),
    ([], "new laravel project called api", r"composer create-project laravel/laravel api"), ([], "new flutter app called todo", r"flutter create todo"),
    ([], "new angular app called admin", r"npx @angular/cli@latest new admin"), ([], "new phoenix app called chat", r"mix phx\.new chat"),
    ([], "new svelte app called ui", r"npx sv create ui"), ([], "create a react native app called mob", r"npx create-expo-app@latest mob"),
    ([], "new vite app called web", r"npm create vite@latest web"), ([], "new rust project called cli", r"cargo new cli"),
    ([], "create a helm chart called web", r"helm create web"), ([], "new gleam project called g1", r"gleam new g1"),
]
PROJ = [  # what this folder can do
    (["bin/rails", "Gemfile"], "start the server", r"bundle exec rails server"), (["bin/rails", "Gemfile"], "migrate the database", r"bundle exec rails db:migrate"),
    (["artisan", "composer.json"], "run it", r"php artisan serve"), (["artisan", "composer.json"], "run migrations", r"php artisan migrate"),
    (["mix.exs"], "run the tests", r"mix test"), (["mix.exs"], "install dependencies", r"mix deps\.get"),
    (["stack.yaml"], "build it", r"stack build"), (["app.cabal"], "run it", r"cabal run"), (["build.sbt"], "run the tests", r"sbt test"),
    (["build.zig"], "run it", r"zig build run"), (["Package.swift"], "build it", r"swift build"), (["project.clj"], "run it", r"lein run"),
    (["dune-project"], "build it", r"dune build"), (["shard.yml"], "install dependencies", r"shards install"), (["x.nimble"], "run it", r"nimble run"),
    (["dub.json"], "run it", r"dub run"), (["gleam.toml"], "run the tests", r"gleam test"), (["rebar.config"], "build it", r"rebar3 compile"),
    (["uv.lock", "pyproject.toml"], "install dependencies", r"uv sync"), (["poetry.lock", "pyproject.toml"], "install dependencies", r"poetry install"),
    (["environment.yml"], "create the environment", r"conda env create -f environment\.yml"), (["tox.ini"], "run tox", r"tox"),
    (["main.tf"], "what would change", r"terraform plan"), (["main.tf"], "deploy it", r"terraform apply"), (["main.tf"], "set up the project", r"terraform init"),
    (["Pulumi.yaml"], "deploy it", r"pulumi up"), (["cdk.json"], "what would change", r"npx cdk diff"), (["playbook.yml"], "run the playbook", r"ansible-playbook playbook\.yml"),
    (["Chart.yaml", "values.yaml"], "lint the chart", r"helm lint \."), (["kustomization.yaml"], "deploy it", r"kubectl apply -k \."),
    (["Vagrantfile"], "start the vm", r"vagrant up"), (["wrangler.toml"], "deploy it", r"npx wrangler deploy"), (["firebase.json"], "deploy it", r"firebase deploy"),
    (["fly.toml"], "show logs", r"fly logs"), (["meson.build"], "build it", r"meson compile -C build"), (["MODULE.bazel"], "build everything", r"bazel build //\.\.\."),
    (["platformio.ini"], "flash the board", r"pio run -t upload"), (["project.godot"], "run the game", r"godot --path \."), (["foundry.toml"], "run the tests", r"forge test"),
    (["hugo.toml"], "preview the site", r"hugo server"), (["_config.yml", "Gemfile"], "preview the site", r"bundle exec jekyll serve"), (["mkdocs.yml"], "preview the docs", r"mkdocs serve"),
    (["dbt_project.yml"], "build the models", r"dbt run"), (["alembic.ini"], "run migrations", r"alembic upgrade head"), (["angular.json", "package.json"], "start the dev server", r"npx ng serve --open"),
    (["prisma/schema.prisma", "package.json"], "browse the database", r"npx prisma studio"), (["flake.nix"], "build it", r"nix build"),
    ([("Taskfile.yml", "version: '3'\ntasks:\n  seed:\n    cmds: [echo]\n  deploy:prod:\n    cmds: [echo]\n")], "run seed", r"task seed"),
    ([("deno.json", '{"tasks": {"dev": "deno run -A main.ts"}}')], "start the dev server", r"deno task dev"),
    ([("Rakefile", "task :publish do\nend\n")], "publish", r"rake publish"),
    ([("pubspec.yaml", "name: x\ndependencies:\n  flutter:\n    sdk: flutter\n")], "run it", r"flutter run"), ([("pubspec.yaml", "name: x\n")], "run it", r"dart run"),
]
LIB = [  # everything else: documented examples, with your values in them
    ([], "terraform list workspaces", r"terraform workspace list"), ([], "kubectl get all pods", r"kubectl get pods.*"),
    ([], "kubernetes logs of a pod", r"kubectl logs.*"), ([], "ansible run a playbook", r"ansible-playbook .*"),
    (["clip.mp4"], "extract audio from clip.mp4 with ffmpeg", r"ffmpeg -i clip\.mp4 .*"), ([], "redis-cli connect to a host", r"redis-cli -[hu] .*"),
    ([], "create a postgres database called shop", r"createdb shop|psql .*shop.*"), ([], "pg_dump a database", r"cmd /c 'pg_dump .*"),
    ([], "aws list s3 buckets", r"aws s3 ls.*"), ([], "gcloud list projects", r"gcloud projects list"), ([], "azure login", r"az login"),
    ([], "heroku show logs", r"heroku logs.*"), ([], "gh create a pull request", r"gh pr create.*"), ([], "glab list merge requests", r"glab mr list.*"),
    ([], "helm list releases", r"helm (?:ls|list).*"), ([], "minikube start", r"minikube start"), ([], "vagrant ssh", r"vagrant ssh.*"),
    ([], "pandoc convert notes.md to pdf", r"pandoc .*notes\.md.*"), ([], "convert image.png to jpg with imagemagick", r"magick .*image\.png.*"),
    ([], "yt-dlp download only audio", r"yt-dlp .*"), ([], "scan open ports with nmap", r"nmap .*"), ([], "sqlite3 open data.db", r"sqlite3 data\.db"),
    ([], "generate an rsa key with openssl", r"openssl gen(?:rsa|pkey).*"), ([], "openssl show certificate cert.pem", r"openssl x509 .*cert\.pem.*"),
    ([], "podman list containers", r"podman ps.*"), ([], "conda list environments", r"conda (?:info --envs|env list)"), ([], "mix run migrations", r"mix ecto\.migrate"),
    ([], "gem list installed gems", r"gem list.*"), ([], "composer update dependencies", r"composer update.*"), ([], "bundle outdated gems", r"bundle.* outdated.*|bundle update.*"),
    ([], "pnpm add a dev dependency", r"pnpm add.*"), ([], "yarn upgrade packages", r"yarn (?:upgrade|up).*"), ([], "bun run a script", r"bun run .*"),
    ([], "deno lint", r"deno lint.*"), ([], "rustup update", r"rustup update.*"), ([], "cargo generate documentation", r"cargo doc.*"),
    ([], "jupyter convert notebook to html", r"jupyter nbconvert .*"), ([], "tmux new session", r"tmux(?: new.*)?", "sh"), ([], "systemctl list failed units", r"systemctl .*--failed.*|systemctl .*failed.*", "sh"),
    ([], "watch disk usage with ncdu", r"ncdu.*", "sh"), ([], "rsync a folder to a remote host", r"rsync .*", "sh"), ([], "journalctl follow logs", r"journalctl .*(?:-f|--follow).*", "sh"),
    ([], "adb list devices", r"adb devices.*"), ([], "adb install app.apk", r"adb install.* app\.apk"), ([], "firebase login", r"firebase login"),
    ([], "vercel deploy to production", r"vercel.* --prod"), ([], "flyctl deploy", r"fly(?:ctl)? deploy.*"), ([], "hugo create a new site", r"hugo new site .*"),
    ([], "elixir new project called shop", r"mix new shop"), ([], "maven create project", r"mvn archetype.*"), ([], "locust load test", r"locust.*"),
    ([], "k6 run script.js", r"k6 run script\.js"), ([], "trivy scan image nginx", r"trivy image nginx"), ([], "act run github actions locally", r"act.*"),
    ([], "git bisect start", r"git bisect start.*"), ([], "docker compose build without cache", r"docker compose build.* --no-cache.*|docker compose build.*"),
]
# things the library must not take over, and nonsense it must not answer
KEEP = [
    ([], "list files", r"Get-ChildItem.*"), ([], "delete notes.txt", r"Remove-Item .*notes\.txt.*"), ([], "what is using port 3000", r".*3000.*"),
    ([], "find big files", r"Get-ChildItem.*"), ([], "make a folder called pics", r"(?:New-Item|mkdir).*pics.*"), ([], "git status", r"git status.*"),
    ([], "undo last commit", r"git reset --soft HEAD~1"), ([], "kill chrome", r"(?:Stop-Process|taskkill).*chrome.*"), ([], "my ip address", r".*[Ii][Pp].*"),
    ([], "asdf qwer zxcv", None), ([], "how do birds fly south", None), ([], "i feel sad", None),
]


def folder(files):
    d = tempfile.mkdtemp(prefix="stack_")
    for f in files:
        name, text = f if isinstance(f, tuple) else (f, "{}" if f.endswith(".json") else "")
        p = os.path.join(d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as h:
            h.write(text)
    return d


def main():
    sh = Shell("ps", ai=False)
    sh.retriever.start_dense().join()
    if not sh.library.load():
        print("FAIL the command library didn't load")
        return 1
    sh.engine.available = lambda w: True
    cases = [(g, *c) for g, cs in (("run", RUN), ("new", NEW), ("project", PROJ), ("library", LIB), ("keep", KEEP)) for c in cs]
    part = next((a.split("=")[1] for a in sys.argv if a.startswith("part=")), "1/1")
    i, n = map(int, part.split("/"))
    cases = cases[i - 1::n]
    old, ok = os.getcwd(), {}
    for group, files, q, want, *fl in cases:
        sh.flavor = fl[0] if fl else "ps"
        os.chdir(folder(files))
        try:
            got = sh.engine.suggest(q, sh.flavor, os.getcwd())[0]
        finally:
            os.chdir(old)
        cmds = [c.command for c in got]
        good = not cmds if want is None else bool(cmds) and re.fullmatch(want, cmds[0]) is not None
        a, b = ok.get(group, (0, 0))
        ok[group] = (a + good, b + 1)
        if not good:
            print(f"FAIL [{group}] {q!r} want {want!r}\n     got " + "\n         ".join(f"{c.score:.2f} {c.source:7} {c.command[:110]}" for c in got[:3]))
    good, total = sum(a for a, _ in ok.values()), sum(b for _, b in ok.values())
    print("stacks: " + "  ".join(f"{g} {a}/{b}" for g, (a, b) in ok.items()) + f"   total {good}/{total}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
