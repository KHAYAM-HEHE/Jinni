"""Execute every safe (read-only) recipe for real in cmd / PowerShell / bash and check it succeeds.

Usage: python tests/test_recipes_run.py [ps|cmd|sh ...]
"""

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khadim.executor import Executor
from khadim.kb import by_id
from khadim.slots import Filled, render

# recipe id -> slot values (None = use defaults)
SAFE = {
    "ls": {}, "ls_all": {}, "ls_names": {}, "ls_size": {}, "ls_time": {}, "ls_recursive": {}, "ls_dirs": {},
    "ls_ext": {"ext": "txt"}, "find_ext": {"ext": "txt"}, "newest_file": {}, "pwd": {},
    "cat": {"file": "notes.txt"}, "head": {"file": "notes.txt"}, "tail": {"file": "notes.txt"},
    "wc_lines": {"file": "notes.txt"}, "wc_words": {"file": "notes.txt"}, "sort_file": {"file": "notes.txt"},
    "uniq": {"file": "notes.txt"}, "grep": {"pattern": "hello"}, "grep_file": {"pattern": "hello", "file": "notes.txt"},
    "grep_ext": {"pattern": "hello", "ext": "txt"}, "grep_names": {"pattern": "hello"}, "find_name": {"name": "note"},
    "find_large": {"size": str(1024)}, "find_small": {"size": str(1024 ** 2)}, "largest_files": {},
    "find_recent": {}, "find_empty": {}, "find_dupes": {}, "count_files": {}, "count_files_rec": {},
    "loc": {"ext": "py"}, "du": {}, "du_sub": {}, "df": {}, "file_info": {"file": "notes.txt"},
    "hash": {"file": "notes.txt"}, "hash_md5": {"file": "notes.txt"}, "json_pretty": {"file": "data.json"},
    "csv_view": {"file": "table.csv"}, "ps": {}, "ps_mem": {}, "ps_cpu": {}, "ip": {}, "hostname": {},
    "whoami": {}, "date": {}, "env": {}, "env_get": {"var": "PATH"}, "path_show": {}, "which": {"name": "python"},
    "recent_ext": {"ext": "txt"}, "count_ext": {"ext": "txt"}, "dirs_recent": {}, "large_ext": {"ext": "txt", "size": "10"},
    "ls_sorted_name": {}, "ext_summary": {}, "dirs_large": {"size": "1"}, "whoami_host": {},
    "env_find": {"pattern": "PATH"}, "uuid": {}, "password": {}, "b64": {"text": "hello"},
    "osver": {}, "uptime": {}, "mem": {}, "cpu": {}, "users": {}, "ziplist": {"file": "a.zip"},
    "version_of": {"name": "python"}, "tree": {},
}
# commands that legitimately exit non-zero when nothing matches, or need tools that may be absent
LENIENT = {"find_dupes", "find_empty", "which", "ziplist", "tree", "csv_view", "version_of", "osver", "uptime", "mem",
           "cpu", "users", "py_run", "dirs_large", "large_ext", "find_large"}


def sandbox() -> str:
    d = tempfile.mkdtemp(prefix="khadim_recipes_")
    os.makedirs(os.path.join(d, "sub"))
    with open(os.path.join(d, "notes.txt"), "w") as f:
        f.write("hello world\nsecond line\nhello again\n")
    with open(os.path.join(d, "sub", "copy.txt"), "w") as f:
        f.write("hello world\nsecond line\nhello again\n")
    with open(os.path.join(d, "data.json"), "w") as f:
        f.write('{"a": 1, "b": [1, 2]}')
    with open(os.path.join(d, "table.csv"), "w") as f:
        f.write("name,size\nx,1\ny,2\n")
    with open(os.path.join(d, "script.py"), "w") as f:
        f.write("print('hi')\n")
    open(os.path.join(d, "empty.log"), "w").close()
    subprocess.run(["tar", "-a", "-c", "-f", "a.zip", "notes.txt"], cwd=d, capture_output=True)
    return d


def main():
    flavors = sys.argv[1:] or ["ps", "cmd", "sh"]
    d = sandbox()
    total_fail = 0
    for flavor in flavors:
        ex = Executor(flavor)
        if flavor == "sh" and not ex.bash_exe:
            print("skip sh: no bash")
            continue
        fails, n = [], 0
        for eid, vals in SAFE.items():
            e = by_id(eid)
            if e is None:
                fails.append(f"{eid}: no such recipe")
                continue
            if not e.template(flavor):
                continue
            slots = e.slots(flavor)
            values = {s: vals.get(s, e.slot_info(s)[1]) for s in slots}
            cmd, _ = render(e, flavor, Filled(values, set(vals), []))
            n += 1
            try:
                p = subprocess.run(ex.argv(cmd, flavor), cwd=d, capture_output=True, text=True, timeout=60,
                                   encoding="utf-8", errors="replace")
                err = (p.stderr or "").strip()
                bad = p.returncode != 0 or (flavor == "ps" and err)
            except subprocess.TimeoutExpired:
                bad, err = True, "timeout"
            if bad and eid not in LENIENT:
                fails.append(f"{eid}: exit={getattr(p, 'returncode', '?')}  {cmd[:90]}\n        {err[:200]}")
        print(f"[{flavor}] {n - len(fails)}/{n} recipes ran cleanly")
        for f in fails:
            print("   FAIL", f)
        total_fail += len(fails)
    sys.exit(1 if total_fail else 0)


if __name__ == "__main__":
    main()
