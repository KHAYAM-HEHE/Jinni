"""Which commands destroy something? Those need a second Enter."""

from __future__ import annotations

import os
import re

# where a program name can start: the line, after an operator, or behind sudo / xargs / -exec
_POS = (r"(?:^|[;&|({`]|\$\(|[\"'](?=\S+\s)|\b(?:sudo|doas|xargs|then|do|else|env|nohup|time|call)\s+(?:-\S+\s+)*"
        r"|-exec(?:dir)?\s+|/c\s+)\s*(?:\S*[\\/])?")

DANGER_RE = re.compile("|".join([
    # deleting files
    _POS + r"(?:rm|del|erase|rd|rmdir|ri|shred|truncate|unlink|srm)(?:\.exe)?(?=\s|$)(?!\s*=)",
    r"\bRemove-(?!Variable\b|Module\b|TypeData\b|Job\b|Event\b|PSSession\b|Alias\b)\w+", r"\bClear-(?:Content|Item\w*|RecycleBin|Disk|EventLog)\b",
    r"\bfind\b.*\s-delete\b", r"\brsync\b.*\s--delete", r"\brobocopy\b.*\s/(?:mir|purge)\b", r"\bgit\s+(?:-\S+\s+)*rm\b",
    # disks and the system
    r"\bformat(?:\.com)?\s+[a-z]:", r"\bFormat-Volume\b", r"\b(?:diskpart|wipefs|fdisk|sfdisk|parted|bcdedit)\b", r"\bmkfs\b",
    r"\bdd\s+.*\bof=", r"\bdd\s+if=", r">\s*/dev/(?:sd|nvme|disk|hd)", r"\bcipher\s+/w", r"\bvssadmin\s+delete",
    r"\breg(?:\.exe)?\s+delete", r"\bsc(?:\.exe)?\s+delete", r"\bschtasks\b.*\s/delete", r"\bnet\s+user\b.*\s/delete",
    r"\bwsl\s+--unregister", r"\bcrontab\s+(?:-\w+\s+)*-r\b", r"\b(?:userdel|deluser)\b",
    r"\bch(?:mod|own)\s+(?:-\w*R|--recursive)", r"\bicacls\b.*\s/(?:reset|remove|deny)", r":\(\)\s*\{",
    # stopping things
    r"\b(?:shutdown|reboot|poweroff|halt)\b", r"\b(?:Stop|Restart)-Computer\b",
    r"\b(?:taskkill|pkill|killall)\b", r"\bStop-Process\b", _POS + r"kill\s", r"\bsystemctl\s+(?:poweroff|reboot|halt)",
    # git: work or history that can't be got back
    r"\bgit\b.*\sreset\s+.*--hard", r"\bgit\b.*\sclean\b", r"\bgit\b.*\sfilter-(?:branch|repo)\b",
    r"\bgit\b.*\spush\b.*(?:\s--force\S*|\s-\w*f\w*(?=\s|$)|\s--delete\b|\s-d\b|\s--mirror\b|\s\+\S|\s:\S)",
    r"\bgit\b.*\scheckout\s+(?:.*\s)?(?:--\s|-f\b|--force\b|\.(?=\s|$))", r"\bgit\b.*\sswitch\s+.*(?:-f\b|--force\b|--discard-changes)",
    r"\bgit\b.*\srestore\b(?!\s+--staged\s+(?!.*(?:-W|--worktree)))", r"\bgit\b.*\sbranch\s+.*(?-i:-D)\b", r"\bgit\b.*\sstash\s+(?:drop|clear)",
    r"\bgit\b.*\sreflog\s+(?:expire|delete)",
    # servers, containers, databases
    r"(?<!-)\bprune\b", r"\bdocker\s+(?:rm|rmi|volume\s+rm|image\s+rm|container\s+rm|network\s+rm)\b",
    r"\bdocker[\s-]compose\b.*\bdown\b.*(?:\s-v\b|--volumes|--rmi)", r"\bkubectl\b.*\s(?:delete|drain|replace\s+--force)\b",
    r"\bhelm\s+(?:uninstall|delete)\b", r"\bterraform\s+(?:destroy|state\s+rm)", r"\bterraform\s+apply\b.*-(?:auto-approve|destroy)",
    r"\baws\b.*\s(?:rm|rb|delete-\S+|terminate-\S+)\b", r"\b(?:gcloud|az)\b.*\sdelete\b", r"\bgh\s+\S+\s+delete\b",
    r"\bdrop\s+(?:table|database|schema|index|view)\b", r"\btruncate\s+table\b", r"\bdelete\s+from\b", r"\bdropdb\b",
    r"\bredis-cli\b.*\bflush(?:all|db)\b",
    # any tool's own "delete" subcommand: `vagrant destroy`, `pulumi stack rm x`, `doctl compute droplet delete 1`
    _POS + r"(?!(?:echo|printf|ls|dir|e?grep|rg|ag|findstr|Select-String|sls|man|tldr|which|where|code|vim?|nano|cd|mkdir|touch|cat|type|say|test|npm\s+run|yarn\s+run)\b)"
    r"[A-Za-z][\w.-]*(?:\s+[A-Za-z][\w:./-]*){0,3}?\s+(?:destroy|delete|purge|wipe|erase|nuke|drop|terminate|unregister|flushall|flushdb|rmi|del)(?=\s|$)",
    r"\b(?:podman|nerdctl)\s+(?:\w+\s+)?rm\b", r"\b(?:lv|vg|pv)remove\b", r"\berase[_-]flash\b",
    r"\b(?:db:(?:drop|reset)|migrate:(?:fresh|reset|refresh)|ecto\.(?:drop|reset))\b", r"\b(?:migrate|db)\s+reset\b",
    # running code straight off the internet
    r"\b(?:curl|wget)\b.*\|\s*(?:sudo\s+(?:-\S+\s+)*)?(?:env\s+)?(?:\S*/)?(?:ba|z|da|k|fi)?sh\b",
    r"\b(?:curl|wget)\b.*\|\s*(?:sudo\s+)?(?:python\d?|node|perl|ruby|php)\b",
    r"\b(?:ba|z|da)?sh\b.*(?:\$\(|<\(|`)\s*(?:curl|wget)\b", r"\b(?:eval|source|\.)\s+.*(?:\$\(|<\(|`)\s*(?:curl|wget)\b",
    r"\b(?:iex|Invoke-Expression)\b", r"\bpowershell\b.*\s-e(?:nc\w*|c)?\s+[A-Za-z0-9+/=]{16,}",
]), re.I)

# `> file` (not >>, 2>&1, nul): replaces a file that's already there
_REDIRECT = re.compile(r"(?<![>\-=\d&])(?:1)?>(?![>&=])\s*(\"[^\"]+\"|'[^']+'|[^\s;|&<>()]+)")


# what a documented example says it does ("Destroy a droplet"): enough to ask twice, whatever the tool
_SAYS = re.compile(r"^(?:forcefully |forcibly |force |recursively |permanently |interactively )*(?:delet|destroy|drop|purg|wip|eras|flush|terminat|overwrit|shred|nuke|format (?:a |the )?(?:disk|partition|drive|volume))", re.I)


def sounds_dangerous(description: str, command: str) -> bool:
    return bool(_SAYS.match(description)) and not re.search(r"--dry-run\b|\s(?:list|ls|show)\b", command)


def is_dangerous(command: str, cwd: str | None = None) -> bool:
    if DANGER_RE.search(command):
        return True
    for m in _REDIRECT.finditer(command):
        target = os.path.expanduser(m.group(1).strip("\"'"))
        if target.lower() not in ("nul", "$null", "/dev/null") and cwd and os.path.isfile(os.path.join(cwd, target)):
            return True
    return False
