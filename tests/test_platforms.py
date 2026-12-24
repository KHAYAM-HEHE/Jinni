"""Every bash recipe, rendered as Linux and macOS would get it: no Windows programs, no GNU-only flags on a Mac."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from jinni import platforms  # noqa: E402
from jinni.kb import ENTRIES  # noqa: E402

fails = []
WINDOWS_ONLY = re.compile(r"\.exe\b|cmd\.exe|powershell|/mnt/[a-z]/|\bclip\b|winget|wslpath|ms-settings")
LINUX_ONLY = re.compile(r"\bapt\b|systemctl|journalctl|nmcli|/proc/|/sys/class|\bip (?:-4 )?(?:addr|link)\b|\bfree -h|lsblk|"
                        r"\bss -|lscpu|lspci|resolvectl|xdg-open|xclip|/etc/os-release|uptime -p|fuser")
GNU_ONLY = re.compile(r"-printf|--max-depth|--threshold|--sort|sed -i '?s/|md5sum|sha256sum|uniq -w|base64 -d|pgrep -af|stat -c")


def render_all(platform, pm="apt"):
    out = {}
    for e in ENTRIES:
        if "sh" in e.cmds:
            out[e.id] = platforms.sh_template(e.id, e.cmds["sh"], platform, pm)
    return out


def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FAIL", msg)


# ---- WSL / Git Bash (Windows host): unchanged
wsl = render_all("wsl")
check(all(wsl[e.id] == e.cmds["sh"] for e in ENTRIES if "sh" in e.cmds), "wsl templates must be the originals")

# ---- Linux desktop
for pm in ("apt", "dnf", "pacman", "zypper"):
    lin = render_all("linux", pm)
    for eid, t in lin.items():
        if t is None:
            continue
        check(eid == "install_pwsh" or not WINDOWS_ONLY.search(t), f"linux/{pm} {eid}: Windows-only -> {t}")
        if pm != "apt":
            check(not re.search(r"\bapt\b", t), f"linux/{pm} {eid}: still apt -> {t}")
check(render_all("linux", "dnf")["install_gcc"] == "sudo dnf install -y gcc gcc-c++ gdb make", "dnf toolchain names")
check(render_all("linux", "pacman")["app_install"] == "sudo pacman -S --noconfirm {{pkg}}", "pacman install")
check(render_all("linux")["open_file"] == "xdg-open {{file}}", "linux opens with xdg-open")

# ---- macOS
mac = render_all("mac")
for eid, t in mac.items():
    if t is None:
        continue
    check(eid == "install_pwsh" or not WINDOWS_ONLY.search(t), f"mac {eid}: Windows-only -> {t}")
    check(not LINUX_ONLY.search(t), f"mac {eid}: Linux-only -> {t}")
    check(not GNU_ONLY.search(t), f"mac {eid}: GNU-only flag -> {t}")
check(mac["install_go"] == "brew install go" and mac["open_file"] == "open {{file}}", "mac uses brew / open")
check(mac["wsl_list"] is None, "no WSL on a Mac")

# ---- the language toolchains are the same everywhere
for eid in ("cpp_run", "go_run_file", "java_run", "py_run", "cargo_run", "rust_run_file"):
    t = next(e for e in ENTRIES if e.id == eid).cmds["sh"]
    check(mac[eid] == t == render_all("linux")[eid], f"{eid} should be identical on Linux and macOS")
    check(".exe" not in t, f"{eid}: bash build must not produce .exe")

n = sum(1 for e in ENTRIES if "sh" in e.cmds)
print(f"platforms: {n} bash recipes checked for linux (apt/dnf/pacman/zypper) and macOS")
if not fails:
    print("platforms: all passed")
sys.exit(1 if fails else 0)
