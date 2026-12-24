"""Which bash Jinni is talking to, and the recipes that differ there.

The `sh` templates in kb.py are written for Ubuntu-style Linux reached from Windows (WSL / Git Bash).
On a real Linux desktop or on macOS a handful of them need a different command; they live here so kb.py
stays one table. `None` means "no such thing on this platform" (the recipe is not offered).
"""
from __future__ import annotations

import os
import re
import shutil
import sys

from .stacks import INSTALL


def detect() -> str:
    """'wsl' (bash reached from Windows, or Linux inside WSL), 'mac', or 'linux'."""
    if os.environ.get("JINNI_PLATFORM"):
        return os.environ["JINNI_PLATFORM"]
    if os.name == "nt":
        return "wsl"
    if sys.platform == "darwin":
        return "mac"
    try:
        with open("/proc/version", encoding="utf-8", errors="replace") as f:
            if "microsoft" in f.read().lower():
                return "wsl"
    except OSError:
        pass
    return "linux"


def linux_pm() -> str:
    """The distro's package manager: apt (Debian/Ubuntu), dnf (Fedora/RHEL), pacman (Arch), zypper (openSUSE)."""
    if os.environ.get("JINNI_LINUX_PM"):
        return os.environ["JINNI_LINUX_PM"]
    for pm in ("apt", "dnf", "pacman", "zypper"):
        if shutil.which(pm):
            return pm
    return "apt"


PLATFORM = detect()

_NOT_HERE = None

# real Linux desktop: no Windows programs to call
LINUX = {
    "open_file": "xdg-open {{file}}", "explorer": "xdg-open {{path}}", "taskmgr": "top",
    "clip_file": "xclip -selection clipboard < {{file}}", "clip_show": "xclip -selection clipboard -o",
    "clip_pwd": "pwd | xclip -selection clipboard", "control": "gnome-control-center", "settings": "gnome-control-center",
    "wsl_list": _NOT_HERE, "wsl_shutdown": _NOT_HERE,
    "open_url": "xdg-open {{site:url}}", "web_search": 'xdg-open "https://www.google.com/search?q={{terms:q}}"',
    "yt_search": 'xdg-open "https://www.youtube.com/results?search_query={{terms:q}}"',
    "calc": "gnome-calculator &", "spring_new": "xdg-open https://start.spring.io",
    "speedtest": "xdg-open https://fast.com", "screenshot": "gnome-screenshot -i",
    "wifi_off": "nmcli radio wifi off", "wifi_on": "nmcli radio wifi on",
    "volume_up": "pactl set-sink-volume @DEFAULT_SINK@ +10%", "volume_down": "pactl set-sink-volume @DEFAULT_SINK@ -10%",
    "mute": "pactl set-sink-mute @DEFAULT_SINK@ toggle",
}

MAC = {
    # Windows / WSL programs
    "open_file": "open {{file}}", "explorer": "open {{path}}", "taskmgr": 'open -a "Activity Monitor"',
    "clip_file": "pbcopy < {{file}}", "clip_show": "pbpaste", "clip_pwd": "pwd | pbcopy",
    "control": 'open -a "System Settings"', "settings": 'open -a "System Settings"',
    "wsl_list": _NOT_HERE, "wsl_shutdown": _NOT_HERE,
    "open_url": "open {{site:url}}", "web_search": 'open "https://www.google.com/search?q={{terms:q}}"',
    "yt_search": 'open "https://www.youtube.com/results?search_query={{terms:q}}"',
    "b64_file": "base64 -i {{file}}",
    "calc": "open -a Calculator", "image_convert": "magick {{file}} {{file:stem}}.{{ext}}", "speedtest": "open https://fast.com", "usb": "system_profiler SPUSBDataType",
    "mac_addr": "ifconfig | grep ether", "disk_cleanup": _NOT_HERE, "reverse_lines": "tail -r {{file}}", "screenshot": "screencapture -i ~/Desktop/screenshot.png",
    "wifi_off": "networksetup -setairportpower en0 off", "wifi_on": "networksetup -setairportpower en0 on",
    "volume_up": "osascript -e 'set volume output volume ((output volume of (get volume settings)) + 10)'",
    "volume_down": "osascript -e 'set volume output volume ((output volume of (get volume settings)) - 10)'",
    "mute": "osascript -e 'set volume output muted not (output muted of (get volume settings))'",
    "replace_ext": "find {{path}} -type f -name '*.{{ext}}' -exec sed -i '' 's/{{old}}/{{new}}/g' {} +",
    # GNU-only flags -> BSD equivalents
    "recent_ext": "find {{path}} -type f -name '*.{{ext}}' -exec stat -f '%m %N' {} + | sort -rn | head -n {{n}} | cut -d' ' -f2-",
    "dirs_large": "du -h -d 1 {{path}} | sort -rh",
    "du_sub": "du -h -d 1 {{path}} | sort -rh",
    "replace_text": "sed -i '' 's/{{old}}/{{new}}/g' {{file}}",
    "find_dupes": "find {{path}} -type f -exec md5 -r {} + | sort | awk '$1==h{print p; print} {h=$1; p=$0}' | uniq",
    "hash": "shasum -a 256 {{file}}", "hash_md5": "md5 {{file}}",
    "b64d": "echo '{{text}}' | base64 -D",
    "ps_mem": "ps aux -m | head -n {{n}}", "ps_cpu": "ps aux -r | head -n {{n}}", "ps_find": "pgrep -lf {{proc}}",
    "kill_port": "lsof -ti tcp:{{port}} | xargs kill",
    "uuid": "uuidgen", "uptime": "uptime", "osver": "sw_vers", "cpu": "sysctl -n machdep.cpu.brand_string",
    "gpu": "system_profiler SPDisplaysDataType", "battery": "pmset -g batt", "mem": "top -l 1 | grep PhysMem",
    "drives": "diskutil list", "ip": "ipconfig getifaddr en0", "adapters": "ifconfig",
    "flushdns": "sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder",
    "users": "dscl . list /Users | grep -v '^_'", "path_add": "echo 'export PATH=\"$PATH:{{target}}\"' >> ~/.zshrc",
    "shutdown": "sudo shutdown -h now", "shutdown_timer": "sudo shutdown -h +{{secs:mins}}", "shutdown_cancel": "sudo killall shutdown",
    "sleep_pc": "pmset sleepnow", "recycle": "rm -rf ~/.Trash/*", "temp_clean": 'rm -rf "$TMPDIR"/*',
    # systemd / NetworkManager / journald -> launchd / networksetup / log
    "services": "launchctl list", "svc_status": "launchctl list | grep {{name}}",
    "svc_restart": "sudo launchctl kickstart -k system/{{name}}", "svc_stop": "sudo launchctl stop {{name}}",
    "svc_start": "sudo launchctl start {{name}}", "startup": "ls ~/Library/LaunchAgents /Library/LaunchAgents",
    "listening": "lsof -iTCP -sTCP:LISTEN -n -P", "wifi_list": "system_profiler SPAirPortDataType",
    "wifi_profiles": "networksetup -listpreferredwirelessnetworks en0",
    "eventlog": "log show --last 1h --predicate 'messageType == error' | tail -n {{n}}",
    # apt -> Homebrew
    "installed": "brew list", "app_install": "brew install {{pkg}}", "app_search": "brew search {{pkg}}",
    "app_upgrade": "brew update && brew upgrade", "app_uninstall": "brew uninstall {{pkg}}",
    "install_python": "brew install python", "install_go": "brew install go", "install_java": "brew install openjdk@21",
    "install_gcc": "xcode-select --install", "install_node": "brew install node", "install_rust": "brew install rustup",
    "install_dotnet": "brew install --cask dotnet-sdk", "install_git": "brew install git",
    "install_docker": "brew install --cask docker",
    "spring_new": "open https://start.spring.io",
}

# apt commands rewritten for the other Linux package managers
_PM = {
    "dnf": [(r"^sudo apt update && sudo apt upgrade -y$", "sudo dnf upgrade -y"), (r"^sudo apt install -y ", "sudo dnf install -y "),
            (r"^sudo apt remove ", "sudo dnf remove "), (r"^apt search ", "dnf search "), (r"^apt list --installed$", "dnf list installed")],
    "pacman": [(r"^sudo apt update && sudo apt upgrade -y$", "sudo pacman -Syu"), (r"^sudo apt install -y ", "sudo pacman -S --noconfirm "),
               (r"^sudo apt remove ", "sudo pacman -R "), (r"^apt search ", "pacman -Ss "), (r"^apt list --installed$", "pacman -Q")],
    "zypper": [(r"^sudo apt update && sudo apt upgrade -y$", "sudo zypper update -y"), (r"^sudo apt install -y ", "sudo zypper install -y "),
               (r"^sudo apt remove ", "sudo zypper remove "), (r"^apt search ", "zypper search "), (r"^apt list --installed$", "zypper search -i")],
}
# toolchain package names differ per distro
_TOOLCHAIN = {
    "dnf": {"install_python": "python3 python3-pip", "install_go": "golang", "install_java": "java-21-openjdk-devel",
            "install_gcc": "gcc gcc-c++ gdb make", "install_node": "nodejs npm", "install_rust": "rust cargo",
            "install_dotnet": "dotnet-sdk-8.0", "install_docker": "docker docker-compose"},
    "pacman": {"install_python": "python python-pip", "install_go": "go", "install_java": "jdk21-openjdk",
               "install_gcc": "base-devel gdb", "install_node": "nodejs npm", "install_rust": "rust",
               "install_dotnet": "dotnet-sdk", "install_docker": "docker docker-compose"},
    "zypper": {"install_python": "python3 python3-pip", "install_go": "go", "install_java": "java-21-openjdk-devel",
               "install_gcc": "gcc gcc-c++ gdb make", "install_node": "nodejs npm", "install_rust": "rust cargo",
               "install_dotnet": "dotnet-sdk-8.0", "install_docker": "docker docker-compose"},
}

# whole commands that differ per package manager
_PM_CMDS = {
    "dnf": {"disk_cleanup": "sudo dnf autoremove -y && sudo dnf clean all"},
    "pacman": {"disk_cleanup": "sudo pacman -Sc --noconfirm"},
    "zypper": {"disk_cleanup": "sudo zypper clean --all"},
}

_MISSING = object()

for _id, _w, _win, _sh, _brew in INSTALL:
    MAC["install_" + _id] = "brew install " + _brew


def sh_template(entry_id: str, default: str, platform: str | None = None, pm: str | None = None):
    """The bash template for this platform (None = not available here)."""
    platform = platform or PLATFORM
    if platform == "wsl":
        return default
    table = MAC if platform == "mac" else LINUX
    t = table.get(entry_id, _MISSING)
    if t is not _MISSING:
        return t
    if platform == "linux":
        pm = pm or linux_pm()
        if entry_id in _PM_CMDS.get(pm, {}):
            return _PM_CMDS[pm][entry_id]
        if pm != "apt" and default.startswith(("sudo apt", "apt ")):
            if entry_id in _TOOLCHAIN.get(pm, {}):
                return f"{_PM[pm][1][1]}{_TOOLCHAIN[pm][entry_id]}"
            for rx, rep in _PM.get(pm, ()):
                if re.search(rx, default):
                    return re.sub(rx, rep, default)
    return default
