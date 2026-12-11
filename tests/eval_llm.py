"""Generator eval through the real RAG path. Usage: python tests/eval_llm.py [model_id]"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("KHADIM_HOME", tempfile.mkdtemp(prefix="khadim_llm_"))

from khadim.shell import Shell

QUERIES = [
    "show me everything thats eating my ram",
    "convert all png images to jpg",
    "how many cores does my cpu have",
    "list files bigger than 5mb sorted by name",
    "show the 3 most recently modified python files",
    "count how many txt files are in subfolders",
    "print my username and computer name",
    "show folders modified this week",
    "list all environment variables that contain python",
    "kill all node processes",
    "show the last 5 git commits by me",
    "find json files containing the word token",
]


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else None
    sh = Shell("ps", ai=True, dense=True)
    if model:
        sh.generator.model_id = model
    sh.retriever.start_dense().join()
    sh.executor.load_ps_commands(os.path.join(sh.home, "ps_commands.txt"))
    t = time.time()
    sh.generator.start().join()
    print(f"model {sh.generator.model_id}: load {time.time() - t:.1f}s status={sh.generator.status} {sh.generator.error or ''}")
    ok = 0
    total = 0.0
    for q in QUERIES:
        cands = sh.suggest(q)
        t = time.time()
        raw = sh.generator.generate(q, sh.flavor, os.getcwd(), sh.examples_for(cands))
        res = sh.generate(q, sh.examples_for(cands))
        dt = time.time() - t
        total += dt
        ok += res is not None
        print(f"\n{q!r}  ({dt:.1f}s for 2 calls)")
        print(f"   kb : {cands[0].command[:110] if cands else '-'}")
        print(f"   llm: {raw[0][:110] if raw else '-'}   # {raw[1][:60] if raw else ''}" + ("" if res else "   [REJECTED]"))
    print(f"\nvalid {ok}/{len(QUERIES)}, avg {total / len(QUERIES) / 2:.1f}s per generation")
    sh.generator.stop()


if __name__ == "__main__":
    main()
