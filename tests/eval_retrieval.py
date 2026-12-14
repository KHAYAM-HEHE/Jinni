"""Retrieval + slot-filling evaluation. Run: python tests/eval_retrieval.py [--dense]"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("JINNI_HOME", tempfile.mkdtemp(prefix="jinni_eval_"))

from jinni.engine import Engine
from jinni.retriever import Memory, Retriever

# (query, expected entry id, substrings that must appear in the PowerShell command)
CASES = [
    ("list files in this directory", "ls", []),
    ("what's in here", "ls", []),
    ("show everything in this folder including hidden stuff", "ls_all", ["-Force"]),
    ("list all the python files", "ls_ext", ["*.py"]),
    ("find every markdown file in subfolders", "find_ext", ["*.md"]),
    ("files bigger than 2gb", "find_large", ["2GB"]),
    ("which files are hogging disk space", "largest_files", []),
    ("show me the 5 biggest files", "largest_files", ["-First 5"]),
    ("what did i change in the last 2 days", "find_recent", ["AddDays(-2)"]),
    ("files I edited today", "find_recent", ["AddDays(-1)"]),
    ("make a folder named reports", "mkdir", ["reports"]),
    ("create new file notes.txt", "touch", ["notes.txt"]),
    ("delete old.log", "rm_file", ["old.log"]),
    ("nuke the build folder", "rm_dir", ["build"]),
    ("get rid of all .tmp files", "rm_ext", ["*.tmp"]),
    ("copy report.pdf to the desktop", "cp", ["report.pdf", "Desktop"]),
    ("move data.csv into archive", "mv", ["data.csv", "archive"]),
    ("rename draft.txt to final.txt", "rename", ["draft.txt", "final.txt"]),
    ("print the contents of config.json", "cat", ["config.json"]),
    ("first 15 lines of app.log", "head", ["15", "app.log"]),
    ("watch server.log as it grows", "tail_f", ["server.log", "-Wait"]),
    ("how many lines does main.py have", "wc_lines", ["main.py"]),
    ("search for 'password' in all files", "grep", ["password"]),
    ("which files mention TODO", "grep_names", ["TODO"]),
    ("find the file called invoice", "find_name", ["invoice"]),
    ("how big is this folder", "du", []),
    ("which subfolder is the largest", "du_sub", []),
    ("how much free space do i have", "df", []),
    ("sha256 of setup.exe", "hash", ["setup.exe"]),
    ("zip up the src folder", "zip", ["src"]),
    ("extract backup.zip", "unzip", ["backup.zip"]),
    ("what programs are running", "ps", []),
    ("what's hogging my memory", "ps_mem", []),
    ("close notepad", "kill", ["notepad"]),
    ("kill process 4242", "kill_pid", ["4242"]),
    ("who is using port 3000", "port_who", ["3000"]),
    ("free port 8080", "kill_port", ["8080"]),
    ("what's my ip", "ip", []),
    ("my public ip address", "ip_public", []),
    ("is github.com reachable", "ping", ["github.com"]),
    ("am i connected to the internet", "internet", []),
    ("download https://example.com/a.zip", "download", ["https://example.com/a.zip"]),
    ("serve this directory on port 9000", "http_server", ["9000"]),
    ("windows version", "osver", []),
    ("how long has my pc been on", "uptime", []),
    ("how much ram do i have", "mem", []),
    ("show the PATH", "path_show", []),
    ("where is python installed", "which", ["python"]),
    ("restart the computer", "restart", []),
    ("lock my screen", "lock", []),
    ("what branch am i on", "git_current", []),
    ("commit everything with message initial import", "git_commit_all", ["initial import"]),
    ("undo my last commit", "git_undo_commit", []),
    ("create a branch called hotfix", "git_newbranch", ["hotfix"]),
    ("switch to main branch", "git_switch", ["main"]),
    ("show recent commits", "git_log", []),
    ("clone https://github.com/user/repo.git", "git_clone", ["https://github.com/user/repo.git"]),
    ("stash my changes", "git_stash", []),
    ("set up a virtual environment", "venv", []),
    ("install requests", "pip_install", ["requests"]),
    ("install dependencies from requirements file", "pip_req", []),
    ("run script.py", "py_run", ["script.py"]),
    ("compile main.cpp with g++", "cpp_compile", ["main.cpp"]),
    ("compile and run my c++ program", "cpp_run", []),
    ("gcc compile hello.c", "c_compile", ["hello.c"]),
    ("build the cmake project", "cmake_build", []),
    ("start the dev server", "npm_run", ["dev"]),
    ("list docker containers", "docker_ps", []),
    ("bring the compose stack up", "compose_up", []),
    ("copy the current path", "clip_pwd", []),
    ("generate a password", "password", []),
    ("set JAVA_HOME to C:\\jdk", "env_set", ["JAVA_HOME"]),
    ("replace http with https in links.txt", "replace_text", ["http", "https", "links.txt"]),
    ("go up a folder", "cd_up", []),
    ("open this folder in explorer", "explorer", []),
    ("open it in vscode", "code", []),
]


def main():
    dense = "--dense" in sys.argv
    mem = Memory(os.path.join(os.environ["JINNI_HOME"], "mem.jsonl"))
    r = Retriever(mem, os.path.join(os.environ["JINNI_HOME"], "cache"))
    if dense:
        r.start_dense().join()
        print("dense:", r.dense_status, r.embedder.error or "")
    eng = Engine(r)
    top1 = top3 = slots_ok = 0
    t = time.time()
    for q, eid, must in CASES:
        cands, _ = eng.suggest(q, "ps")
        ids = [c.entry_id for c in cands]
        hit1 = ids[:1] == [eid]
        hit3 = eid in ids[:3]
        top1 += hit1
        top3 += hit3
        c = next((c for c in cands if c.entry_id == eid), None)
        sok = c is not None and all(m in c.command for m in must)
        slots_ok += sok
        if not hit1 or not sok:
            flag = ("   " if hit1 else ("~3 " if hit3 else "XX ")) + ("" if sok else "[slots] ")
            print(f"{flag}{q!r}: want {eid}, got {ids[:3]}" + (f"\n      → {c.command[:120]}" if c and not sok else ""))
    n = len(CASES)
    print(f"\n{'hybrid' if dense else 'sparse'}: top1 {top1}/{n} ({top1/n:.0%})  top3 {top3}/{n} ({top3/n:.0%})  "
          f"slots {slots_ok}/{n}  avg {1000*(time.time()-t)/n:.0f} ms/query")


if __name__ == "__main__":
    main()
