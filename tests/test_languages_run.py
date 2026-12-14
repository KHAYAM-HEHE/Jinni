"""End to end: write a real hello-world, ask Jinni in plain English, run its top suggestion, check the output.

Languages whose toolchain isn't on PATH are skipped (reported, not failed).
Usage: python tests/test_languages_run.py [ps|cmd ...]
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("JINNI_HOME", tempfile.mkdtemp(prefix="jinni_home_"))
os.environ.setdefault("npm_config_yes", "true")  # npx tsx without the "Ok to proceed?" prompt

from jinni.executor import Executor  # noqa: E402
from jinni.shell import Shell  # noqa: E402

GO_MAIN = 'package main\nimport "fmt"\nfunc main() { fmt.Println("hello from go") }\n'
PROGRAMS = [
    # (name, tool that must exist, files, what you'd type, expected output)
    ("c++", "g++", {"hello.cpp": '#include <iostream>\nint main(){ std::cout << "hello from c++" << std::endl; }\n'},
     "compile and run my c++ program", "hello from c++"),
    ("c", "gcc", {"hello.c": '#include <stdio.h>\nint main(){ printf("hello from c\\n"); return 0; }\n'},
     "compile and run the c program", "hello from c"),
    ("python", "python", {"hello.py": 'print("hello from python")\n'}, "run it", "hello from python"),
    ("go file", "go", {"main.go": GO_MAIN}, "run the go program", "hello from go"),
    ("go module", "go", {"go.mod": "module hello\n\ngo 1.21\n", "main.go": GO_MAIN}, "run it", "hello from go"),
    ("java", "javac", {"Main.java": 'class Main { public static void main(String[] a) { System.out.println("hello from java"); } }\n'},
     "compile and run", "hello from java"),
    ("java source", "java", {"Hi.java": 'class Hi { public static void main(String[] a) { System.out.println("hi from java"); } }\n'},
     "run java source file directly", "hi from java"),
    ("node", "node", {"hello.js": 'console.log("hello from node")\n'}, "run hello.js", "hello from node"),
    ("rust", "rustc", {"main.rs": 'fn main() { println!("hello from rust"); }\n'}, "run main.rs", "hello from rust"),
    ("ruby", "ruby", {"hi.rb": 'puts "hello from ruby"\n'}, "run hi.rb", "hello from ruby"),
    ("php", "php", {"hi.php": '<?php echo "hello from php\\n";\n'}, "run hi.php", "hello from php"),
]


def main():
    flavors = sys.argv[1:] or ["ps", "cmd"]
    sh = Shell("ps", ai=False)
    sh.retriever.start_dense().join()
    old = os.getcwd()
    fails, skipped, ok = [], [], 0
    for flavor in flavors:
        sh.flavor = flavor
        ex = Executor(flavor)
        for name, tool, files, query, want in PROGRAMS:
            if not shutil.which(tool):
                if flavor == flavors[0]:
                    skipped.append(f"{name} ({tool} not installed)")
                continue
            d = tempfile.mkdtemp(prefix="run_")
            for fn, src in files.items():
                with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
                    f.write(src)
            os.chdir(d)
            try:
                cands = sh.suggest(query)
            finally:
                os.chdir(old)
            cmd = cands[0].command if cands else ""
            try:
                p = subprocess.run(ex.argv(cmd, flavor), cwd=d, capture_output=True, text=True, timeout=240,
                                   encoding="utf-8", errors="replace")
                out, code = (p.stdout or "") + (p.stderr or ""), p.returncode
            except subprocess.TimeoutExpired:
                out, code = "timeout", -1
            if code == 0 and want in out:
                ok += 1
                print(f"[{flavor}] ok   {name:12} {query!r} -> {cmd}")
            else:
                fails.append(name)
                print(f"[{flavor}] FAIL {name:12} {query!r} -> {cmd}\n        exit={code} {out.strip()[:300]}")
    for s in skipped:
        print("skip", s)
    print(f"languages_run: {ok} ran, {len(fails)} failed, {len(skipped)} skipped")
    if not fails:
        print("languages_run: all passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
