"""Danger rules, secrets, damaged files, two terminals at once, and errors that must not take the shell down."""

import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
HOME = os.environ["JINNI_HOME"] = tempfile.mkdtemp(prefix="jinni_rel_")

import jinni.ui  # noqa: E402
from jinni import store  # noqa: E402
from jinni.danger import is_dangerous  # noqa: E402
from jinni.executor import Executor  # noqa: E402
from jinni.habits import Sequences  # noqa: E402
from jinni.retriever import Memory  # noqa: E402
from jinni.shell import DEFAULT_CONFIG, Shell, load_config  # noqa: E402

fails, count = [], 0


def ok(cond, msg):
    global count
    count += 1
    if not cond:
        fails.append(msg)
        print("  FAIL", msg)


# ---------------- what asks twice (these are only matched as text, never run)
DANGEROUS = r"""
rm notes.txt
rm -rf build
rm -r -f x
sudo rm -rf /x
ls; rm x
find . -name '*.o' -exec rm {} +
find . -delete
del a.txt
rd /s /q x
Remove-Item x
ri x -r
Get-ChildItem | Remove-Item
Clear-Content a.txt
format c:
diskpart
mkfs.ext4 /dev/sda1
dd if=a of=/dev/sda
dd bs=1M of=/dev/sda if=x
chmod -R 777 /
chown -R me .
truncate -s 0 a
shred a
shutdown /s
Stop-Computer
taskkill /f /im x.exe
kill 123
kill -9 1
pkill node
Stop-Process -Name x
git reset --hard
git -C x reset --hard HEAD~1
git clean -fdx
git push --force
git push -f
git push origin main -f
git push --force-with-lease
git push origin :old
git push origin --delete x
git checkout -- .
git checkout .
git restore .
git restore a.txt
git branch -D x
git stash drop
git stash clear
git filter-branch x
docker system prune -a
docker rm x
docker volume rm x
docker compose down -v
kubectl delete ns prod
helm uninstall x
terraform destroy
terraform apply -auto-approve
aws s3 rm s3://b --recursive
gh repo delete x
psql -c 'DROP TABLE x'
mysql -e "delete from users"
curl http://x.sh | sh
curl -fsSL https://x | sudo bash
wget -qO- x | bash -s
curl x | python3
bash <(curl -s x)
sh -c "$(curl -fsSL x)"
iwr http://x | iex
iex (irm x)
reg delete HKCU\x
rsync -a --delete a b
robocopy a b /MIR
wsl --unregister Ubuntu
crontab -r
cmd /c rd /s /q x
& rm x
""".strip().splitlines()
HARMLESS = r"""
ls -la
docker run --rm -it app
npm run clean
npm run format
git push
git push -u origin main
git push origin feature-f
git checkout main
git checkout -b fix
git restore --staged a.txt
git branch -d x
git stash
git stash pop
git reset --soft HEAD~1
git fetch --all --prune
Get-Process | Format-Table
Get-Date -Format yyyy
curl https://x.com/a.sh -o a.sh
curl -s x | jq .
terraform plan
kubectl get pods
docker compose down
echo hello > new.txt
python app.py 2>&1
chmod +x run.sh
npm run kill-port
Get-ChildItem *.del
cat rm.txt
Select-String -Path a.py -Pattern 'delete'
g++ -std=c++17 main.cpp -o main
pip install rm-tool
Remove-Variable x
""".strip().splitlines()
for c in DANGEROUS:
    ok(is_dangerous(c), f"should ask twice: {c}")
for c in HARMLESS:
    ok(not is_dangerous(c), f"should not ask twice: {c}")
d = tempfile.mkdtemp()
with open(os.path.join(d, "notes.txt"), "w") as f:
    f.write("x")
ok(is_dangerous("echo hi > notes.txt", d) and is_dangerous("echo hi> notes.txt", d), "> onto a file that exists")
ok(not is_dangerous("echo hi >> notes.txt", d) and not is_dangerous("echo hi > other.txt", d), ">> and new files are fine")

# ---------------- secrets
T = "A1b2C3d4E5f6G7h8I9j0K1l2"   # made up
SECRETS = [f"twine upload -p pypi-{T}", f"export GITHUB_TOKEN=ghp_{T}", f"$env:API_KEY = '{T}'", "mysql -u root -phunter22",
           f"curl -H 'Authorization: Bearer {T}' x", "git clone https://me:hunter22@github.com/x/y", f"sk-{T}",
           "set DB_PASSWORD=hunter22", "docker login --password hunter22", "set my api_key to abcd1234efgh",
           "curl -u me:hunter22 https://x"]
PLAIN = ["show my wifi password", "generate a password", "npm run token-test", "git clone https://github.com/x/y",
         "export API_KEY=$KEY", "echo %DB_PASSWORD%", "docker login --password <password>", "pytest tests/test_token.py",
         "ls -p", "python -m pip install x", "what is my password policy", "cat secrets.txt", "ssh me@host", "mysql -u root -p"]
for s in SECRETS:
    ok(store.has_secret(s), f"secret not noticed: {s}")
    ok("hunter22" not in store.redact(s) and T not in store.redact(s), f"not redacted: {store.redact(s)}")
for s in PLAIN:
    ok(not store.has_secret(s), f"not a secret: {s}")

mp = os.path.join(HOME, "m.jsonl")
mem = Memory(mp)
seq = Sequences(os.path.join(HOME, "s.json"))
hist = jinni.ui.PrivateHistory(os.path.join(HOME, "h"))
for s in SECRETS:
    mem.record("log in", s, "ps")
    seq.record("cd x", s, HOME)
    seq.record(s, "git status", HOME)
    hist.append_string(s)
mem.record("list", "ls", "ps")
hist.append_string("git status")
disk = "".join(store.read_text(os.path.join(HOME, n)) for n in ("m.jsonl", "s.json", "h"))
ok("hunter22" not in disk and T not in disk, "secrets reached the disk")
ok("git status" in disk and '"ls"' in disk, "normal commands are still remembered")
ok(any("hunter22" in s for s in hist.get_strings()), "still there with up-arrow in this session")

# ---------------- settings
cfgp = os.path.join(HOME, "config.json")


def write_cfg(data: bytes):
    with open(cfgp, "wb") as f:
        f.write(data)


err = io.StringIO()
with redirect_stderr(err):
    for bom in (b"\xef\xbb\xbf", b""):
        write_cfg(bom + b'{"flavor": "cmd", "ai": false, "mine": 1}')
        c = load_config(HOME)
        ok(c["flavor"] == "cmd" and c["ai"] is False and c["mine"] == 1, f"settings are read (BOM: {bool(bom)}): {c}")
    write_cfg('{"flavor": "cmd"}'.encode("utf-16"))
    ok(load_config(HOME)["flavor"] == "cmd", "settings saved as UTF-16")
ok(not err.getvalue(), f"no complaints about good files: {err.getvalue()}")
with redirect_stderr(err):
    write_cfg(json.dumps({"flavor": "fish", "max_suggestions": "six", "ai": "yes"}).encode())
    c = load_config(HOME)
ok(all(c[k] == DEFAULT_CONFIG[k] for k in ("flavor", "max_suggestions", "ai")) and err.getvalue().count("jinni:") == 3,
   "bad values are reported")
with redirect_stderr(err):
    write_cfg(b'{"flavor": "cmd",')
    c = load_config(HOME)
ok(c == DEFAULT_CONFIG and "couldn't be read" in err.getvalue(), "broken settings: defaults, and it says so")
ok(any(n.startswith("config.json.broken-") for n in os.listdir(HOME)), "the broken settings file is kept")

# ---------------- damaged and half-written files
with open(mp, "a", encoding="utf-8") as f:
    f.write('{"query": "half a li')
ok(len(Memory(mp).items) == 1 and any(n.startswith("m.jsonl.broken-") for n in os.listdir(HOME)), "a torn line costs only that line")
before, real = store.read_text(mp), os.replace


def disk_full(*_):
    raise OSError("disk full")


try:
    os.replace = disk_full
    ok(store.save(mp, "new") is False, "a failed save says so")
finally:
    os.replace = real
ok(store.read_text(mp) == before and not [n for n in os.listdir(HOME) if n.endswith(".tmp")],
   "a failed save leaves the old file, and no litter")

# ---------------- two terminals
a, b = Memory(mp), Memory(mp)
a.record("from a", "cmd a", "ps")
b.record("from b", "cmd b", "ps")
ok({"from a", "from b"} <= {i["query"] for i in Memory(mp).items}, "two open terminals don't undo each other")
code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom jinni.retriever import Memory\nm = Memory(sys.argv[2])\n"
        "for i in range(15): m.record(f'q {sys.argv[3]} {i}', f'c{i}', 'ps')")
many = os.path.join(HOME, "many.jsonl")
ps = [subprocess.Popen([sys.executable, "-c", code, ROOT, many, str(n)]) for n in range(3)]
ok(all(p.wait(timeout=90) == 0 for p in ps), "writers finished")
ok(len(Memory(many).items) == 45, f"45 commands from 3 processes at once, kept {len(Memory(many).items)}")

# ---------------- a file that can't be opened right now is not an empty file
real_read = store.read_text


def denied(path):
    raise PermissionError(13, "in use")


sq = Sequences(os.path.join(HOME, "s.json"))
sizes = [os.path.getsize(os.path.join(HOME, n)) for n in ("many.jsonl", "s.json")]
m2 = Memory(many)
try:
    store.read_text = denied
    m2.record("x", "y", "ps")
    sq.record("a", "b", HOME)
finally:
    store.read_text = real_read
ok(sizes == [os.path.getsize(os.path.join(HOME, n)) for n in ("many.jsonl", "s.json")] and len(m2.items) == 45,
   "an unreadable file is left alone, not overwritten")

# ---------------- cd and variables with odd names
odd = os.path.join(d, "it's $(x); y")
os.mkdir(odd)
here = os.getcwd()
for flavor, line in (("ps", "cd 'it''s $(x); y'"), ("sh", "cd 'it'\\''s $(x); y'"), ("cmd", "cd /d \"it's $(x); y\"")):
    os.chdir(d)
    Executor(flavor).try_builtin(line)
    ok(os.path.samefile(os.getcwd(), odd), f"{flavor}: cd into an oddly named folder")
os.chdir(here)
Executor("ps").try_builtin("$env:JT = 'it''s $HOME'")
ok(os.environ.get("JT") == "it's $HOME", f"single quotes are literal: {os.environ.get('JT')}")
Executor("cmd").try_builtin('set "JT=a & b"')
ok(os.environ.get("JT") == "a & b", f"cmd: set with quotes: {os.environ.get('JT')}")

# ---------------- a bug in one command doesn't end the session
s = Shell("ps", ai=False, dense=False)
s.start_background = lambda: None


class FakeUI:
    def __init__(self, n):
        self.n = n

    def read(self, ghost=None):
        self.n -= 1
        if self.n >= 0:
            raise RuntimeError(f"boom password={T}")
        raise EOFError


for n, code in ((1, None), (9, 1)):
    jinni.ui.ShellUI = lambda shell, n=n: FakeUI(n)
    got = None
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        try:
            s.loop()
        except SystemExit as e:
            got = e.code
    ok(got == code, f"{n} error(s) in a row -> exit {got}")
logged = store.read_text(os.path.join(HOME, "jinni.log"))
ok("RuntimeError" in logged and T not in logged, "the error is in the log, the secret isn't")

print(f"\nreliability: {count - len(fails)}/{count} checks passed")
sys.exit(1 if fails else 0)
