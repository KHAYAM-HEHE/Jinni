"""Personal memory: commands you actually ran come back first (★) for similar requests."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["KHADIM_HOME"] = tempfile.mkdtemp(prefix="khadim_mem_")

from khadim.shell import Shell

sh = Shell("ps", ai=False, dense=True)
sh.retriever.start_dense().join()
fails = []

before = sh.suggest("show my project files")
print("before:", [c.command for c in before[:2]])

# user accepted a suggestion but edited it before running
sh._learn("Get-ChildItem -Recurse -Include *.py,*.md", "show my project files", None)
sh._learn("Get-ChildItem -Recurse -Include *.py,*.md", "show my project files", None)

for q in ("show my project files", "list the project files"):
    after = sh.suggest(q)
    print(f"after  ({q!r}):", [(c.source, c.command) for c in after[:2]])
    if not (after and after[0].source == "memory" and "Include *.py,*.md" in after[0].command):
        fails.append(f"memory candidate should rank first for {q!r}")

unrelated = sh.suggest("what is using port 3000")
if any(c.source == "memory" for c in unrelated):
    fails.append("memory leaked into an unrelated request")

# persisted to disk and reloaded
sh2 = Shell("ps", ai=False, dense=False)
if not sh2.memory.items:
    fails.append("memory not persisted")

# memory is per shell flavor
sh2.flavor = "cmd"
if any(c.source == "memory" for c in sh2.suggest("show my project files")):
    fails.append("ps memory should not appear in cmd flavor")

print("\nmemory:", "all passed" if not fails else fails)
sys.exit(1 if fails else 0)
