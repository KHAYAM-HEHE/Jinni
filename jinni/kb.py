"""Command knowledge base.

Every entry is a *recipe*: a set of natural-language intents, a comment
template, and per-shell command templates with ``{{slot}}`` placeholders.
Slot types are inferred from the slot name (see ``SLOT_TYPES``) and can be
overridden per entry with ``d={...}`` defaults or ``rx=[...]`` regexes whose
named groups capture slot values straight from the user's query.

Flavors: ``cmd``, ``ps`` (PowerShell) and ``sh`` (bash / WSL). If an entry has
no ``cmd`` template, the PowerShell one is wrapped for cmd automatically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

# slot name -> (type, default). default None => required
SLOT_TYPES: dict[str, tuple[str, str | None]] = {
    "path": ("path", "."),
    "target": ("path", None),
    "file": ("file", None),
    "src": ("path", None),
    "dst": ("path", None),
    "newname": ("name", None),
    "ext": ("ext", None),
    "ext2": ("ext", None),
    "pattern": ("text", None),
    "text": ("text", None),
    "msg": ("text", None),
    "old": ("text", None),
    "new": ("text", None),
    "value": ("text", None),
    "name": ("name", None),
    "proc": ("name", None),
    "branch": ("name", None),
    "pkg": ("names", None),
    "user": ("name", None),
    "city": ("name", ""),
    "var": ("envvar", None),
    "n": ("number", "10"),
    "size": ("size", "100MB"),
    "days": ("days", "7"),
    "secs": ("secs", "60"),
    "port": ("port", None),
    "host": ("host", None),
    "url": ("url", None),
    "pid": ("number", None),
    "archive": ("name", "archive"),
    "image": ("name", None),
    "script": ("name", "dev"),
    "site": ("name", None),
    "terms": ("text", None),
    "proj": ("rxname", "myproject"),
    "dirs": ("names", None),   # only "called X" / "named X" names a new project
}

PLACEHOLDER_RE = re.compile(r"\{\{(\w+)(?::(\w+))?\}\}")


@dataclass
class Entry:
    id: str
    intents: list[str]
    comment: str
    cmds: dict[str, str]
    defaults: dict[str, str] = field(default_factory=dict)
    rx: list[re.Pattern] = field(default_factory=list)
    danger: bool = False
    tags: str = ""

    def template(self, flavor: str) -> str | None:
        if flavor == "sh" and "sh" in self.cmds:
            from .platforms import sh_template  # Linux desktop / macOS variants
            return sh_template(self.id, self.cmds["sh"])
        if flavor in self.cmds:
            return self.cmds[flavor]
        if flavor == "cmd" and "ps" in self.cmds:
            ps = self.cmds["ps"].replace('"', '\\"')
            return f'powershell -NoProfile -Command "{ps}"'
        return None

    def slots(self, flavor: str) -> list[str]:
        t = self.template(flavor) or ""
        seen: list[str] = []
        for m in PLACEHOLDER_RE.finditer(t + " " + self.comment):
            if m.group(1) not in seen:
                seen.append(m.group(1))
        return seen

    def slot_info(self, slot: str) -> tuple[str, str | None]:
        typ, default = SLOT_TYPES.get(slot, ("text", None))
        if slot in self.defaults:
            default = self.defaults[slot]
        return typ, default


ENTRIES: list[Entry] = []


def E(id, intents, comment, cmd=None, ps=None, sh=None, d=None, rx=None, danger=False, tags=""):
    cmds = {}
    if cmd is not None:
        cmds["cmd"] = cmd
    if ps is not None:
        cmds["ps"] = ps
    if sh is not None:
        cmds["sh"] = sh
    ENTRIES.append(Entry(id, intents, comment, cmds, d or {},
                         [re.compile(r, re.I) for r in (rx or [])], danger, tags))


SIZE_COL = "@{n='Size(KB)';e={[math]::Round($_.Length/1KB,1)}}"
MB_COL = "@{n='MB';e={[math]::Round($_.Length/1MB,2)}}"

# ---------------------------------------------------------------- listing
E("ls", ["list files", "show files in this directory", "what is in this folder",
         "list directory contents", "show me what's here", "ls", "dir", "list everything in here"],
  "List files and folders in {{path}}",
  cmd="dir {{path}}", ps="Get-ChildItem {{path}}", sh="ls -l {{path}}")
E("ls_all", ["list all files including hidden ones", "show hidden files", "list everything with hidden files",
             "show dotfiles"],
  "List all files in {{path}}, including hidden ones",
  cmd="dir /a {{path}}", ps="Get-ChildItem -Force {{path}}", sh="ls -la {{path}}")
E("ls_names", ["list only file names", "just the names of files", "bare file list", "file names only"],
  "Print just the names of entries in {{path}}",
  cmd="dir /b {{path}}", ps="(Get-ChildItem {{path}}).Name", sh="ls -1 {{path}}")
E("ls_size", ["list files sorted by size", "show biggest files first", "sort files by size",
              "files ordered by size largest first"],
  "List files in {{path}} sorted by size, largest first",
  cmd="dir /o-s /a-d {{path}}",
  ps=f"Get-ChildItem {{{{path}}}} -File | Sort-Object Length -Descending | Format-Table Name, {SIZE_COL}, LastWriteTime",
  sh="ls -lS {{path}}")
E("ls_time", ["list files sorted by date", "newest files first", "sort by modified time",
              "recently changed files in this folder", "latest files"],
  "List files in {{path}} sorted by last-modified time, newest first",
  cmd="dir /o-d {{path}}", ps="Get-ChildItem {{path}} | Sort-Object LastWriteTime -Descending",
  sh="ls -lt {{path}}")
E("ls_recursive", ["list all files recursively", "list files in all subfolders", "every file under this folder",
                   "recursive file listing"],
  "Recursively list every file under {{path}}",
  cmd="dir /s /b /a-d {{path}}", ps="Get-ChildItem {{path}} -Recurse -File | Select-Object -ExpandProperty FullName",
  sh="find {{path}} -type f")
E("ls_dirs", ["list only folders", "show directories only", "list subdirectories", "what folders are here"],
  "List only the folders in {{path}}",
  cmd="dir /ad /b {{path}}", ps="Get-ChildItem {{path}} -Directory", sh="find {{path}} -maxdepth 1 -mindepth 1 -type d")
E("ls_ext", ["list files with extension", "show all ext files", "list python files", "show text files here",
             "which ext files are in this folder"],
  "List *.{{ext}} files in {{path}}",
  cmd="dir /b {{path}}\\*.{{ext}}", ps="Get-ChildItem {{path}} -Filter *.{{ext}}", sh="ls -l {{path}}/*.{{ext}}")
E("find_ext", ["find all ext files recursively", "find every python file in subfolders",
               "search for files with extension in all folders", "locate all pdf files"],
  "Recursively find all *.{{ext}} files under {{path}}",
  cmd="dir /s /b {{path}}\\*.{{ext}}",
  ps="Get-ChildItem {{path}} -Recurse -File -Filter *.{{ext}} | Select-Object -ExpandProperty FullName",
  sh="find {{path}} -type f -name '*.{{ext}}'")
E("tree", ["show directory tree", "folder structure", "tree view of folders", "display hierarchy of files",
           "show folder tree"],
  "Show the directory tree of {{path}} including files",
  cmd="tree /f {{path}}", ps="tree /f {{path}}", sh="tree {{path}} 2>/dev/null || find {{path}} | sed -e 's/[^-][^\\/]*\\//  |/g'")
E("newest_file", ["most recently modified file", "latest file", "newest file in this folder", "last changed file"],
  "Show the most recently modified file in {{path}}",
  cmd="dir /b /o-d /a-d {{path}}",
  ps="Get-ChildItem {{path}} -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1",
  sh="ls -t {{path}} | head -n 1")

E("recent_ext", ["most recently modified ext files", "latest python files", "n newest files of type",
                 "show the newest log files"],
  "Show the {{n}} most recently modified *.{{ext}} files under {{path}}",
  ps="Get-ChildItem {{path}} -Recurse -File -Filter *.{{ext}} | Sort-Object LastWriteTime -Descending | Select-Object -First {{n}} FullName, LastWriteTime",
  sh="find {{path}} -type f -name '*.{{ext}}' -printf '%T@ %p\\n' | sort -rn | head -n {{n}} | cut -d' ' -f2-",
  d={"n": "5"})
E("count_ext", ["count ext files", "how many python files are there", "number of txt files in subfolders"],
  "Count *.{{ext}} files under {{path}} (recursively)",
  cmd="dir /s /b {{path}}\\*.{{ext}} | %SystemRoot%\\System32\\find.exe /c /v \"\"", ps="(Get-ChildItem {{path}} -Recurse -File -Filter *.{{ext}}).Count",
  sh="find {{path}} -type f -name '*.{{ext}}' | wc -l")
E("dirs_recent", ["folders modified recently", "directories changed in the last days", "which folders changed this week"],
  "List folders under {{path}} modified in the last {{days}} days",
  ps="Get-ChildItem {{path}} -Recurse -Directory | Where-Object LastWriteTime -gt (Get-Date).AddDays(-{{days}})",
  sh="find {{path}} -type d -mtime -{{days}}")
E("large_ext", ["large ext files", "big video files over size", "find pdfs larger than"],
  "Find *.{{ext}} files under {{path}} larger than {{size}}",
  ps=f"Get-ChildItem {{{{path}}}} -Recurse -File -Filter *.{{{{ext}}}} | Where-Object Length -gt {{{{size}}}} | Sort-Object Length -Descending | Select-Object FullName, {MB_COL}",
  sh="find {{path}} -type f -name '*.{{ext}}' -size +{{size:find}} -exec ls -lh {} +", d={"size": "10MB"})
E("dirs_large", ["folders bigger than size", "directories larger than", "which folders are over size", "big folders"],
  "List subfolders of {{path}} whose total size exceeds {{size}}",
  ps="Get-ChildItem {{path}} -Directory | ForEach-Object { [pscustomobject]@{Folder=$_.Name; Bytes=(Get-ChildItem $_.FullName -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum} } | Where-Object Bytes -gt {{size}} | Sort-Object Bytes -Descending | Select-Object Folder, @{n='MB';e={[math]::Round($_.Bytes/1MB,1)}}",
  sh="du -h --max-depth=1 --threshold={{size:find}} {{path}} | sort -rh", d={"size": "1GB"})
E("ls_sorted_name", ["list files sorted by name", "alphabetical file list", "sort files alphabetically"],
  "List files in {{path}} sorted by name",
  cmd="dir /on {{path}}", ps="Get-ChildItem {{path}} | Sort-Object Name", sh="ls -l {{path}} | sort -k9")
E("ext_summary", ["what types of files are here", "file types summary", "count files by extension"],
  "Count files under {{path}} grouped by extension",
  ps="Get-ChildItem {{path}} -Recurse -File | Group-Object Extension | Sort-Object Count -Descending | Select-Object Count, Name",
  sh="find {{path}} -type f | sed -n 's/.*\\.//p' | sort | uniq -c | sort -rn")

# ---------------------------------------------------------------- navigation
E("pwd", ["where am i", "print working directory", "current directory path", "show current folder", "pwd"],
  "Print the current working directory",
  cmd="cd", ps="Get-Location", sh="pwd")
E("cd", ["go to folder", "change directory to", "open directory", "cd into", "navigate to", "move into folder", "enter folder"],
  "Change the current directory to {{target}}",
  cmd="cd /d {{target}}", ps="cd {{target}}", sh="cd {{target}}")
E("cd_up", ["go up one level", "go back to parent folder", "cd up", "go to parent directory", "move up a directory",
             "go up a folder", "back one folder"],
  "Go up to the parent directory",
  cmd="cd ..", ps="cd ..", sh="cd ..")
E("cd_up2", ["go up two folders", "go up two levels", "cd up twice", "back two directories", "up 2 folders"],
  "Go up two directories",
  cmd="cd ..\\..", ps="cd ..\\..", sh="cd ../..")
E("cd_home", ["go home", "go to my home directory", "cd to user folder", "take me home"],
  "Go to your home directory",
  cmd="cd /d %USERPROFILE%", ps="cd ~", sh="cd ~")

# ---------------------------------------------------------------- create / delete / copy
E("mkdir", ["create a folder", "make a new directory", "new folder called", "mkdir", "make directory named"],
  "Create a new folder named {{name}}",
  cmd="mkdir {{name}}", ps="New-Item -ItemType Directory -Path {{name}}", sh="mkdir -p {{name}}")
E("mkdir_many", ["make several folders", "create folders a b and c", "make 3 folders", "create directories src and tests"],
  "Create the folders {{dirs}}",
  cmd="mkdir {{dirs}}", ps="New-Item -ItemType Directory -Path {{dirs:comma}}", sh="mkdir -p {{dirs}}",
  rx=[r"\b(?:folders|directories|dirs)\s+(?:called\s+|named\s+)?(?P<dirs>[\w.-]+(?:(?:\s*,\s*|\s+and\s+|\s+)[\w.-]+)+)\s*$"])
E("mkdir_cd", ["create a folder and go into it", "make directory and cd into it", "make a new folder and enter it",
                "create a directory and move into it", "new folder and go inside"],
  "Create folder {{name}} and change into it",
  cmd="mkdir {{name}} && cd {{name}}", ps="New-Item -ItemType Directory -Path {{name}}; cd {{name}}",
  sh="mkdir -p {{name}} && cd {{name}}")
E("touch", ["create an empty file", "make a new file", "new file called", "touch file", "create blank file named"],
  "Create an empty file {{file}}",
  cmd="if not exist {{file}} type nul > {{file}}", ps="New-Item -ItemType File -Path {{file}}", sh="touch {{file}}")
E("rm_file", ["delete a file", "remove file", "erase file", "rm file", "get rid of this file"],
  "Delete the file {{file}}",
  cmd="del {{file}}", ps="Remove-Item {{file}}", sh="rm {{file}}", danger=True)
E("rm_dir", ["delete a folder and everything in it", "remove directory recursively", "delete folder", "rm -rf folder",
             "wipe this directory"],
  "Permanently delete folder {{target}} and all its contents",
  cmd="rmdir /s /q {{target}}", ps="Remove-Item -Recurse -Force {{target}}", sh="rm -rf {{target}}", danger=True)
E("rm_ext", ["delete all files with extension", "remove all ext files", "delete every log file here", "clean up tmp files"],
  "Delete all *.{{ext}} files in {{path}}",
  cmd="del /q {{path}}\\*.{{ext}}", ps="Remove-Item {{path}}\\*.{{ext}}", sh="rm {{path}}/*.{{ext}}", danger=True)
E("rm_ext_rec", ["delete all ext files recursively in all subfolders", "remove every pyc file in subdirectories"],
  "Recursively delete every *.{{ext}} file under {{path}}",
  cmd="del /s /q {{path}}\\*.{{ext}}", ps="Get-ChildItem {{path}} -Recurse -Filter *.{{ext}} | Remove-Item",
  sh="find {{path}} -type f -name '*.{{ext}}' -delete", danger=True)
E("rm_empty_dirs", ["delete empty folders", "remove empty directories"],
  "Remove all empty folders under {{path}}",
  ps="Get-ChildItem {{path}} -Recurse -Directory | Where-Object { -not (Get-ChildItem $_.FullName -Force) } | Remove-Item",
  sh="find {{path}} -type d -empty -delete", danger=True)
E("cp", ["copy a file", "copy file to", "duplicate file", "make a copy of"],
  "Copy {{src}} to {{dst}}",
  cmd="copy {{src}} {{dst}}", ps="Copy-Item {{src}} {{dst}}", sh="cp {{src}} {{dst}}",
  rx=[r"(?:copy|duplicate)\s+(?P<src>\S+)\s+(?:to|into|as)\s+(?:the\s+|my\s+)?(?!clipboard\b)(?P<dst>\S+)"])
E("cp_all", ["copy everything to a folder", "copy all files and folders to", "copy the whole folder contents to"],
  "Copy everything here (folders too) into {{dst}}",
  cmd="xcopy * {{dst}} /e /i", ps="Copy-Item * {{dst}} -Recurse", sh="cp -r * {{dst}}",
  rx=[r"\bcopy\s+(?:everything|all(?:\s+files)?|it\s+all)\s+(?:here\s+)?(?:to|into)\s+(?:the\s+|my\s+)?(?P<dst>\S+)"])
E("backup_file", ["make a backup of a file", "back up this file", "save a copy of file before editing", "backup file"],
  "Copy {{file}} to {{file}}.bak",
  cmd="copy {{file}} {{file}}.bak", ps="Copy-Item {{file}} {{file}}.bak", sh="cp {{file}} {{file}}.bak")
E("cp_dir", ["copy a folder", "copy directory recursively", "copy whole folder with contents", "backup folder to"],
  "Recursively copy folder {{src}} to {{dst}}",
  cmd="xcopy /e /i /h {{src}} {{dst}}", ps="Copy-Item -Recurse {{src}} {{dst}}", sh="cp -r {{src}} {{dst}}",
  rx=[r"copy\s+(?:the\s+)?(?:folder|directory)\s+(?P<src>\S+)\s+(?:to|into)\s+(?P<dst>\S+)"])
E("mv", ["move file", "move a file to another folder", "move to", "mv"],
  "Move {{src}} to {{dst}}",
  cmd="move {{src}} {{dst}}", ps="Move-Item {{src}} {{dst}}", sh="mv {{src}} {{dst}}",
  rx=[r"move\s+(?P<src>\S+)\s+(?:to|into)\s+(?:the\s+|my\s+)?(?P<dst>\S+)"])
E("mv_ext", ["move all ext files to folder", "move every image into a folder"],
  "Move all *.{{ext}} files into {{dst}}",
  cmd="move *.{{ext}} {{dst}}", ps="Move-Item *.{{ext}} {{dst}}", sh="mv *.{{ext}} {{dst}}",
  rx=[r"\b(?:to|into)\s+(?:the\s+|my\s+|a\s+)?(?P<dst>[\w.~/\\:-]+)"])
E("cp_ext", ["copy all ext files to folder", "copy every txt file into a folder", "copy all images to",
             "back up all files of a type into a folder"],
  "Copy all *.{{ext}} files into {{dst}}",
  cmd="copy *.{{ext}} {{dst}}", ps="Copy-Item *.{{ext}} {{dst}}", sh="cp *.{{ext}} {{dst}}",
  rx=[r"\b(?:to|into)\s+(?:the\s+|my\s+|a\s+)?(?P<dst>[\w.~/\\:-]+)"])
E("rename", ["rename a file", "rename to", "change the name of file", "rename folder"],
  "Rename {{src}} to {{newname}}",
  cmd="ren {{src}} {{newname}}", ps="Rename-Item {{src}} {{newname}}", sh="mv {{src}} {{newname}}",
  rx=[r"rename\s+(?P<src>\S+)\s+(?:to|as|into)\s+(?P<newname>\S+)"])
E("rename_ext", ["change extension of all files", "rename all ext files to ext2", "convert extension of every file"],
  "Change the extension of all *.{{ext}} files to .{{ext2}}",
  cmd="ren *.{{ext}} *.{{ext2}}",
  ps="Get-ChildItem *.{{ext}} | Rename-Item -NewName { $_.BaseName + '.{{ext2}}' }",
  sh="for f in *.{{ext}}; do mv \"$f\" \"${f%.{{ext}}}.{{ext2}}\"; done",
  rx=[r"\.?\b(?P<ext>(?!all|the|these|my|every|files?)\w{1,5})\s+(?:files?\s+)?(?:to|into)\s+\.?(?P<ext2>\w{1,5})\s*(?:files?)?\s*$"])
E("symlink", ["create a symbolic link", "make a symlink", "link folder", "create shortcut link"],
  "Create a symbolic link {{dst}} pointing to {{src}}",
  cmd="mklink /d {{dst}} {{src}}", ps="New-Item -ItemType SymbolicLink -Path {{dst}} -Target {{src}}",
  sh="ln -s {{src}} {{dst}}")

# ---------------------------------------------------------------- reading files
E("cat", ["show contents of file", "print file", "read file", "display file", "cat", "view the file", "open and show text"],
  "Print the contents of {{file}}",
  cmd="type {{file}}", ps="Get-Content {{file}}", sh="cat {{file}}")
E("head", ["first lines of a file", "show top n lines of file", "head of file", "beginning of file"],
  "Show the first {{n}} lines of {{file}}",
  ps="Get-Content {{file}} -TotalCount {{n}}", sh="head -n {{n}} {{file}}")
E("line_n", ["show line 5 of file", "print a specific line", "what is on line 10"],
  "Show line {{n}} of {{file}}",
  ps="Get-Content {{file}} | Select-Object -Index ({{n}} - 1)", sh="sed -n '{{n}}p' {{file}}",
  rx=[r"\bline\s+(?:number\s+)?(?P<n>\d+)"])
E("reverse_lines", ["print file backwards", "reverse the lines of a file", "show file in reverse order"],
  "Show {{file}} with its lines in reverse order",
  ps="$l = @(Get-Content {{file}}); [array]::Reverse($l); $l", sh="tac {{file}}")
E("tail", ["last lines of a file", "show bottom n lines", "tail of file", "end of file"],
  "Show the last {{n}} lines of {{file}}",
  ps="Get-Content {{file}} -Tail {{n}}", sh="tail -n {{n}} {{file}}")
E("tail_f", ["follow log file live", "watch file for changes", "tail -f", "stream new lines of log", "monitor log"],
  "Follow {{file}} and print new lines as they are written",
  ps="Get-Content {{file}} -Wait -Tail 20", sh="tail -f {{file}}")
E("less", ["page through file", "view long file one page at a time", "scroll through file"],
  "Page through {{file}} one screen at a time",
  cmd="more {{file}}", ps="Get-Content {{file}} | more", sh="less {{file}}")
E("wc_lines", ["count lines in file", "how many lines in file", "line count", "number of lines"],
  "Count the lines in {{file}}",
  cmd="%SystemRoot%\\System32\\find.exe /c /v \"\" {{file}}", ps="(Get-Content {{file}} | Measure-Object -Line).Lines", sh="wc -l {{file}}")
E("wc_words", ["count words in file", "how many words", "word count"],
  "Count the words in {{file}}",
  ps="(Get-Content {{file}} | Measure-Object -Word).Words", sh="wc -w {{file}}")
E("sort_file", ["sort lines of file", "sort file alphabetically", "sort text file"],
  "Print the lines of {{file}} sorted",
  cmd="sort {{file}}", ps="Get-Content {{file}} | Sort-Object", sh="sort {{file}}")
E("uniq", ["unique lines in file", "remove duplicate lines", "deduplicate lines"],
  "Print the unique lines of {{file}}",
  ps="Get-Content {{file}} | Sort-Object -Unique", sh="sort -u {{file}}")
E("json_pretty", ["pretty print json file", "format json", "view json nicely"],
  "Pretty-print the JSON in {{file}}",
  cmd="python -m json.tool {{file}}", ps="Get-Content {{file}} -Raw | ConvertFrom-Json | ConvertTo-Json -Depth 20",
  sh="python3 -m json.tool {{file}}")
E("csv_view", ["view csv as table", "show csv file in columns", "open csv"],
  "Show {{file}} as a table",
  ps="Import-Csv {{file}} | Format-Table", sh="column -s, -t < {{file}} | less -S")

# ---------------------------------------------------------------- writing files
E("write_text", ["write text to file", "put text into a file", "save text in file", "overwrite file with text", "echo into file",
                  "make a file with text in it", "create a file containing"],
  "Write \"{{text}}\" into {{file}} (overwrites)",
  cmd="echo {{text}}> {{file}}", ps="Set-Content -Path {{file}} -Value '{{text}}'", sh="echo '{{text}}' > {{file}}",
  rx=[r"(?:write|put|save)\s+['\"]?(?P<text>.+?)['\"]?\s+(?:to|in|into)\s+(?:the\s+)?(?:file\s+)?(?P<file>\S+)$",
      r"(?P<file>[\w.\\/-]+\.\w+)\s+(?:with|containing|that\s+says|saying)\s+(?:the\s+text\s+)?['\"]?(?P<text>.+?)['\"]?$"])
E("append_text", ["append text to file", "add a line to file", "add text at the end of file"],
  "Append \"{{text}}\" to the end of {{file}}",
  cmd="echo {{text}}>> {{file}}", ps="Add-Content -Path {{file}} -Value '{{text}}'", sh="echo '{{text}}' >> {{file}}",
  rx=[r"(?:append|add)\s+(?:the\s+)?(?:line\s+|text\s+)?['\"]?(?P<text>.+?)['\"]?\s+(?:to|into)\s+(?:the\s+)?(?:end of\s+)?(?:file\s+)?(?P<file>\S+)$"])
E("replace_text", ["replace text in file", "find and replace in file", "substitute word in file", "change all occurrences"],
  "Replace every \"{{old}}\" with \"{{new}}\" in {{file}}",
  ps="(Get-Content {{file}}) -replace '{{old}}', '{{new}}' | Set-Content {{file}}",
  sh="sed -i 's/{{old}}/{{new}}/g' {{file}}",
  rx=[r"replace\s+['\"]?(?P<old>.+?)['\"]?\s+with\s+['\"]?(?P<new>.+?)['\"]?(?:\s+in\s+(?P<file>[^\s*]+\.\w+))?$"])
E("replace_ext", ["replace text in all ext files", "find and replace across every file of a type",
                  "replace word in all txt files", "change text in every python file"],
  "Replace every \"{{old}}\" with \"{{new}}\" in all *.{{ext}} files below {{path}}",
  ps="Get-ChildItem {{path}} -Recurse -File -Filter *.{{ext}} | ForEach-Object { (Get-Content $_.FullName) -replace '{{old}}', '{{new}}' | Set-Content $_.FullName }",
  sh="find {{path}} -type f -name '*.{{ext}}' -exec sed -i 's/{{old}}/{{new}}/g' {} +",
  rx=[r"replace\s+['\"]?(?P<old>[^'\"]+?)['\"]?\s+with\s+['\"]?(?P<new>[^'\"]+?)['\"]?\s+in\s+(?:all|every|each)\b"])
E("redirect_out", ["save command output to file", "redirect output into file", "write output of command to file"],
  "Run `{{text}}` and save its output to {{file}}",
  cmd="{{text}} > {{file}}", ps="{{text}} | Out-File {{file}}", sh="{{text}} > {{file}}")
E("edit", ["edit file", "open file in editor", "modify file in notepad", "nano"],
  "Open {{file}} in a text editor",
  cmd="notepad {{file}}", ps="notepad {{file}}", sh="nano {{file}}")
E("code", ["open in vs code", "open folder in vscode", "code .", "open project in editor"],
  "Open {{path}} in Visual Studio Code",
  cmd="code {{path}}", ps="code {{path}}", sh="code {{path}}",
  rx=[r"(?P<path>[\w.\\/-]+\.\w+)\s+(?:in|with)\s+(?:vs\s*code|vscode|code)\b"])
E("open_file", ["open file with default app", "launch this file", "open the document", "open pdf", "start file"],
  "Open {{file}} with its default application",
  cmd="start \"\" {{file}}", ps="Invoke-Item {{file}}", sh="explorer.exe {{file}}")
E("explorer", ["open folder in file explorer", "show this folder in explorer", "open explorer here", "open file manager"],
  "Open {{path}} in File Explorer",
  cmd="explorer {{path}}", ps="Invoke-Item {{path}}", sh="explorer.exe {{path}}")

# ---------------------------------------------------------------- searching
E("grep", ["search for text in files", "find files containing text", "grep recursively", "which files contain word",
           "search inside files for"],
  "Search all files under {{path}} for \"{{pattern}}\"",
  cmd="findstr /s /i /n /c:\"{{pattern}}\" {{path}}\\*",
  ps="Get-ChildItem {{path}} -Recurse -File | Select-String -Pattern '{{pattern}}'",
  sh="grep -rni '{{pattern}}' {{path}}")
E("grep_file", ["search text in a file", "find word in file", "grep file for", "find lines containing in file",
                 "grep word in file"],
  "Show lines in {{file}} that contain \"{{pattern}}\"",
  cmd="findstr /i /n /c:\"{{pattern}}\" {{file}}", ps="Select-String -Path {{file}} -Pattern '{{pattern}}'",
  sh="grep -ni '{{pattern}}' {{file}}",
  rx=[r"^grep\s+(?:-\w+\s+)*['\"]?(?P<pattern>[^'\"]+?)['\"]?\s+(?P<file>[\w./\\-]+\.\w+)$"])
E("grep_ext", ["search text in all ext files", "find word inside python files", "grep only in js files",
                 "search for word in python files", "look for string in source files"],
  "Search *.{{ext}} files under {{path}} for \"{{pattern}}\"",
  cmd="findstr /s /i /n /c:\"{{pattern}}\" {{path}}\\*.{{ext}}",
  ps="Get-ChildItem {{path}} -Recurse -Filter *.{{ext}} | Select-String -Pattern '{{pattern}}'",
  sh="grep -rni --include='*.{{ext}}' '{{pattern}}' {{path}}")
E("grep_names", ["list files that contain text", "only file names containing word", "which files mention"],
  "List the names of files under {{path}} that contain \"{{pattern}}\"",
  cmd="findstr /s /i /m /c:\"{{pattern}}\" {{path}}\\*",
  ps="Get-ChildItem {{path}} -Recurse -File | Select-String -Pattern '{{pattern}}' -List | Select-Object -ExpandProperty Path",
  sh="grep -rli '{{pattern}}' {{path}}")
E("find_name", ["find file by name", "search for a file named", "locate file called", "where is the file",
                "find files with name"],
  "Find files under {{path}} whose name contains \"{{name}}\"",
  cmd="dir /s /b {{path}}\\*{{name}}*",
  ps="Get-ChildItem {{path}} -Recurse -Filter *{{name}}* | Select-Object -ExpandProperty FullName",
  sh="find {{path}} -iname '*{{name}}*'")
E("find_large", ["find files larger than", "files bigger than size", "find big files over", "huge files above"],
  "Find files under {{path}} larger than {{size}}",
  ps=f"Get-ChildItem {{{{path}}}} -Recurse -File -ErrorAction SilentlyContinue | Where-Object Length -gt {{{{size}}}} | Sort-Object Length -Descending | Select-Object FullName, {MB_COL}",
  sh="find {{path}} -type f -size +{{size:find}} -exec ls -lh {} +")
E("find_small", ["find files smaller than", "tiny files under size"],
  "Find files under {{path}} smaller than {{size}}",
  ps=f"Get-ChildItem {{{{path}}}} -Recurse -File | Where-Object Length -lt {{{{size}}}} | Select-Object FullName, {MB_COL}",
  sh="find {{path}} -type f -size -{{size:find}}")
E("largest_files", ["largest files", "top n biggest files", "what is taking up space", "biggest files on disk",
                    "which files use the most space"],
  "Show the {{n}} largest files under {{path}}",
  ps=f"Get-ChildItem {{{{path}}}} -Recurse -File -ErrorAction SilentlyContinue | Sort-Object Length -Descending | Select-Object -First {{{{n}}}} FullName, {MB_COL}",
  sh="find {{path}} -type f -exec du -h {} + 2>/dev/null | sort -rh | head -n {{n}}")
E("find_recent", ["files modified in the last days", "recently changed files", "files edited today",
                  "what changed this week", "files updated recently"],
  "Find files under {{path}} modified in the last {{days}} days",
  ps="Get-ChildItem {{path}} -Recurse -File | Where-Object LastWriteTime -gt (Get-Date).AddDays(-{{days}})",
  sh="find {{path}} -type f -mtime -{{days}}")
E("find_old", ["files older than days", "files not modified in days", "old files"],
  "Find files under {{path}} not modified in more than {{days}} days",
  cmd="forfiles /p {{path}} /s /d -{{days}} /c \"cmd /c echo @path\"",
  ps="Get-ChildItem {{path}} -Recurse -File | Where-Object LastWriteTime -lt (Get-Date).AddDays(-{{days}})",
  sh="find {{path}} -type f -mtime +{{days}}")
E("find_empty", ["find empty files", "zero byte files", "empty files"],
  "Find empty (0-byte) files under {{path}}",
  ps="Get-ChildItem {{path}} -Recurse -File | Where-Object Length -eq 0", sh="find {{path}} -type f -empty")
E("find_dupes", ["find duplicate files", "identical files", "files with same content"],
  "Find duplicate files under {{path}} by comparing hashes",
  ps="Get-ChildItem {{path}} -Recurse -File | Get-FileHash | Group-Object Hash | Where-Object Count -gt 1 | ForEach-Object { $_.Group.Path; '' }",
  sh="find {{path}} -type f -exec md5sum {} + | sort | uniq -w32 -dD")
E("count_files", ["count files in folder", "how many files are here", "number of files in directory"],
  "Count the files in {{path}}",
  cmd="dir /a-d /b {{path}} | %SystemRoot%\\System32\\find.exe /c /v \"\"", ps="(Get-ChildItem {{path}} -File).Count",
  sh="find {{path}} -maxdepth 1 -type f | wc -l")
E("count_files_rec", ["count all files recursively", "total number of files including subfolders"],
  "Count every file under {{path}} recursively",
  cmd="dir /s /a-d /b {{path}} | %SystemRoot%\\System32\\find.exe /c /v \"\"", ps="(Get-ChildItem {{path}} -Recurse -File).Count",
  sh="find {{path}} -type f | wc -l")
E("loc", ["count lines of code", "how many lines of code in ext files", "total lines in all python files"],
  "Count total lines across all *.{{ext}} files under {{path}}",
  ps="(Get-ChildItem {{path}} -Recurse -Filter *.{{ext}} | Get-Content | Measure-Object -Line).Lines",
  sh="find {{path}} -name '*.{{ext}}' -print0 | xargs -0 cat | wc -l")
E("diff", ["compare two files", "diff files", "difference between files", "are these files the same"],
  "Show differences between {{src}} and {{dst}}",
  cmd="fc {{src}} {{dst}}", ps="Compare-Object (Get-Content {{src}}) (Get-Content {{dst}})", sh="diff {{src}} {{dst}}")

# ---------------------------------------------------------------- disk / file info
E("du", ["folder size", "how big is this folder", "size of directory", "disk usage of folder", "total size"],
  "Show the total size of {{path}}",
  ps="'{0:N2} MB' -f ((Get-ChildItem {{path}} -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1MB)",
  sh="du -sh {{path}}")
E("du_sub", ["size of each subfolder", "which folder is biggest", "folder sizes sorted", "disk usage per directory"],
  "Show the size of each subfolder of {{path}}, biggest first",
  ps="Get-ChildItem {{path}} -Directory | ForEach-Object { [pscustomobject]@{Folder=$_.Name; MB=[math]::Round(((Get-ChildItem $_.FullName -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum)/1MB,1)} } | Sort-Object MB -Descending",
  sh="du -h --max-depth=1 {{path}} | sort -rh")
E("df", ["disk space", "free space on drives", "how much storage is left", "disk free", "check hard drive space"],
  "Show used and free space on all drives",
  ps="Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{n='UsedGB';e={[math]::Round($_.Used/1GB,1)}}, @{n='FreeGB';e={[math]::Round($_.Free/1GB,1)}}, Root",
  sh="df -h")
E("drives", ["list drives", "show all disks", "what drives do i have"],
  "List the available drives",
  cmd="fsutil fsinfo drives", ps="Get-Volume", sh="lsblk")
E("file_info", ["file details", "file properties", "info about file", "when was file modified", "stat"],
  "Show detailed properties of {{file}}",
  cmd="dir {{file}}", ps="Get-Item {{file}} | Format-List *", sh="stat {{file}}")
E("hash", ["sha256 checksum of file", "file hash", "verify checksum", "compute hash"],
  "Compute the SHA-256 hash of {{file}}",
  cmd="certutil -hashfile {{file}} SHA256", ps="Get-FileHash {{file}} -Algorithm SHA256", sh="sha256sum {{file}}")
E("hash_md5", ["md5 checksum of file", "md5 hash"],
  "Compute the MD5 hash of {{file}}",
  cmd="certutil -hashfile {{file}} MD5", ps="Get-FileHash {{file}} -Algorithm MD5", sh="md5sum {{file}}")
E("hide", ["hide a file", "make file hidden", "set hidden attribute"],
  "Mark {{file}} as hidden",
  cmd="attrib +h {{file}}", ps="(Get-Item {{file}}).Attributes += 'Hidden'")
E("readonly", ["make file read only", "set file to read-only", "protect file from changes"],
  "Make {{file}} read-only",
  cmd="attrib +r {{file}}", ps="Set-ItemProperty {{file}} -Name IsReadOnly -Value $true", sh="chmod a-w {{file}}")
E("chmod_x", ["make script executable", "chmod +x", "give execute permission"],
  "Make {{file}} executable", sh="chmod +x {{file}}")
E("chown", ["change file owner", "take ownership of file"],
  "Take ownership of {{target}}",
  cmd="takeown /f {{target}} /r /d y", ps="takeown /f {{target}} /r /d y", sh="sudo chown -R $USER {{target}}")

# ---------------------------------------------------------------- archives
E("zip", ["zip a folder", "compress folder into zip", "create zip archive", "make a zip of"],
  "Compress {{src}} into {{archive}}.zip",
  cmd="%SystemRoot%\\System32\\tar.exe -a -c -f {{archive}}.zip {{src}}", ps="Compress-Archive -Path {{src}} -DestinationPath {{archive}}.zip",
  sh="zip -r {{archive}}.zip {{src}}", d={"src": "."})
E("unzip", ["unzip file", "extract zip", "decompress archive", "unpack zip"],
  "Extract {{file}} into {{path}}",
  cmd="(if not exist {{path}} mkdir {{path}}) & %SystemRoot%\\System32\\tar.exe -xf {{file}} -C {{path}}", ps="Expand-Archive {{file}} -DestinationPath {{path}}", sh="unzip {{file}} -d {{path}}")
E("targz", ["create tar.gz", "tar and gzip folder", "make tarball"],
  "Create {{archive}}.tar.gz from {{src}}",
  cmd="tar -czf {{archive}}.tar.gz {{src}}", ps="tar -czf {{archive}}.tar.gz {{src}}", sh="tar -czf {{archive}}.tar.gz {{src}}",
  d={"src": "."})
E("untar", ["extract tar.gz", "untar", "unpack tarball", "extract tgz"],
  "Extract the tarball {{file}}",
  cmd="tar -xzf {{file}}", ps="tar -xzf {{file}}", sh="tar -xzf {{file}}")
E("unzip_all", ["unzip everything", "extract all zip files", "unzip every archive here"],
  "Extract every .zip here into a folder of the same name",
  ps="Get-ChildItem *.zip | ForEach-Object { Expand-Archive $_.FullName -DestinationPath $_.BaseName -Force }",
  cmd='for %f in (*.zip) do (mkdir "%~nf" 2>nul & %SystemRoot%\\System32\\tar.exe -xf "%f" -C "%~nf")',
  sh='for f in *.zip; do unzip -o "$f" -d "${f%.zip}"; done')
E("ziplist", ["list contents of zip", "what is inside archive", "show files in zip"],
  "List the files inside {{file}} without extracting",
  cmd="%SystemRoot%\\System32\\tar.exe -tf {{file}}", ps="tar -tf {{file}}", sh="unzip -l {{file}}")

# ---------------------------------------------------------------- processes
E("ps", ["list running processes", "show all processes", "what is running", "task list", "running programs",
         "what programs are running right now", "what apps are open"],
  "List running processes",
  cmd="tasklist", ps="Get-Process", sh="ps aux")
E("ps_mem", ["processes using most memory", "top memory hogs", "what is using my ram", "highest ram usage"],
  "Show the {{n}} processes using the most memory",
  ps="Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First {{n}} Name, Id, @{n='MB';e={[math]::Round($_.WorkingSet64/1MB)}}",
  sh="ps aux --sort=-%mem | head -n {{n}}")
E("ps_cpu", ["processes using most cpu", "top cpu usage", "what is slowing down my computer", "cpu hogs",
              "what is using my cpu", "high cpu usage", "why is my pc slow"],
  "Show the {{n}} processes using the most CPU time",
  ps="Get-Process | Sort-Object CPU -Descending | Select-Object -First {{n}} Name, Id, CPU",
  sh="ps aux --sort=-%cpu | head -n {{n}}")
E("ps_find", ["find process by name", "is process running", "check if program is running", "search for process"],
  "Find running processes matching \"{{proc}}\"",
  cmd="tasklist | findstr /i {{proc}}", ps="Get-Process *{{proc}}*", sh="pgrep -af {{proc}}")
E("kill", ["kill process by name", "stop a running program", "end task", "force close app", "terminate process"],
  "Force-kill every process named {{proc}}",
  cmd="taskkill /im {{proc}}.exe /f", ps="Stop-Process -Name {{proc}} -Force", sh="pkill -f {{proc}}", danger=True)
E("kill_pid", ["kill process by pid", "kill process id", "terminate pid"],
  "Force-kill the process with PID {{pid}}",
  cmd="taskkill /pid {{pid}} /f", ps="Stop-Process -Id {{pid}} -Force", sh="kill -9 {{pid}}", danger=True)
E("port_who", ["what is using port", "which process is on port", "who is listening on port", "check port usage"],
  "Show which process is using port {{port}}",
  cmd="netstat -ano | findstr :{{port}}",
  ps="Get-NetTCPConnection -LocalPort {{port}} -ErrorAction SilentlyContinue | Select-Object LocalAddress, LocalPort, State, OwningProcess, @{n='Process';e={(Get-Process -Id $_.OwningProcess).Name}}",
  sh="sudo lsof -i :{{port}}")
E("kill_port", ["kill process on port", "free up port", "stop whatever is running on port"],
  "Kill the process listening on port {{port}}",
  ps="Get-NetTCPConnection -LocalPort {{port}} | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }",
  sh="fuser -k {{port}}/tcp", danger=True)
E("start", ["start a program", "launch application", "run app", "open program"],
  "Launch {{name}}",
  cmd="start {{name}}", ps="Start-Process {{name}}", sh="{{name}} &")
E("admin", ["run as administrator", "open admin shell", "elevated powershell", "sudo"],
  "Open an elevated (administrator) PowerShell window",
  cmd="powershell -Command \"Start-Process powershell -Verb RunAs\"", ps="Start-Process powershell -Verb RunAs",
  sh="sudo -i")
E("taskmgr", ["open task manager"], "Open Task Manager", cmd="taskmgr", ps="taskmgr", sh="taskmgr.exe")
E("services", ["list running services", "show services", "what services are running"],
  "List running services",
  cmd="sc query", ps="Get-Service | Where-Object Status -eq Running",
  sh="systemctl list-units --type=service --state=running")
E("svc_status", ["status of service", "is service running", "check service"],
  "Show the status of service {{name}}",
  cmd="sc query {{name}}", ps="Get-Service {{name}}", sh="systemctl status {{name}}")
E("svc_restart", ["restart service", "restart a windows service", "restart the spooler service",
                   "restart the print spooler"],
  "Restart the {{name}} service",
  cmd="net stop {{name}} && net start {{name}}", ps="Restart-Service {{name}}", sh="sudo systemctl restart {{name}}")
E("svc_stop", ["stop service", "disable service temporarily"],
  "Stop the {{name}} service",
  cmd="net stop {{name}}", ps="Stop-Service {{name}}", sh="sudo systemctl stop {{name}}", danger=True)
E("svc_start", ["start service", "turn on service"],
  "Start the {{name}} service",
  cmd="net start {{name}}", ps="Start-Service {{name}}", sh="sudo systemctl start {{name}}")
E("startup", ["startup programs", "what runs at boot", "apps that start with windows"],
  "List programs that run at startup",
  ps="Get-CimInstance Win32_StartupCommand | Select-Object Name, Command, Location",
  sh="systemctl list-unit-files --state=enabled")
E("schtasks", ["scheduled tasks", "list cron jobs", "show scheduled jobs"],
  "List scheduled tasks",
  cmd="schtasks /query /fo table", ps="Get-ScheduledTask | Where-Object State -ne Disabled", sh="crontab -l")

# ---------------------------------------------------------------- network
E("ip", ["my ip address", "show local ip", "what is my ip", "ipconfig", "network addresses"],
  "Show this machine's local IP addresses",
  cmd="ipconfig", ps="Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, IPAddress",
  sh="ip -4 addr show")
E("ip_public", ["public ip address", "external ip", "what is my internet ip"],
  "Show your public IP address",
  cmd="curl -s https://api.ipify.org", ps="Invoke-RestMethod https://api.ipify.org", sh="curl -s https://api.ipify.org")
E("ping", ["ping host", "check if host is reachable", "is website up", "ping server"],
  "Ping {{host}} to test reachability",
  cmd="ping {{host}}", ps="Test-Connection {{host}}", sh="ping -c 4 {{host}}")
E("internet", ["check internet connection", "am i online", "is the internet working", "test network connectivity"],
  "Ping a public DNS server to check internet connectivity",
  cmd="ping 8.8.8.8", ps="Test-Connection 8.8.8.8 -Count 4", sh="ping -c 4 8.8.8.8")
E("tracert", ["trace route to host", "traceroute", "network path to server"],
  "Trace the network route to {{host}}",
  cmd="tracert {{host}}", ps="Test-NetConnection {{host}} -TraceRoute", sh="traceroute {{host}}")
E("dns", ["dns lookup", "resolve domain", "nslookup", "what ip does domain point to"],
  "Look up DNS records for {{host}}",
  cmd="nslookup {{host}}", ps="Resolve-DnsName {{host}}", sh="dig {{host}}")
E("port_test", ["is port open on host", "test connection to port", "check if remote port is reachable", "telnet port"],
  "Test whether {{host}} accepts connections on port {{port}}",
  ps="Test-NetConnection {{host}} -Port {{port}}", sh="nc -zv {{host}} {{port}}")
E("listening", ["listening ports", "open ports on this machine", "which ports are open", "netstat"],
  "List TCP ports this machine is listening on",
  cmd="netstat -ano | findstr LISTENING",
  ps="Get-NetTCPConnection -State Listen | Sort-Object LocalPort | Select-Object LocalAddress, LocalPort, OwningProcess",
  sh="ss -tlnp")
E("download", ["download file from url", "fetch file from internet", "wget", "save url to disk"],
  "Download {{url}} into the current folder",
  cmd="curl -LO {{url}}", ps="Invoke-WebRequest {{url}} -OutFile (Split-Path {{url}} -Leaf)", sh="curl -LO {{url}}")
E("http_get", ["http get request", "curl url", "fetch api response", "call rest api"],
  "Send an HTTP GET to {{url}} and print the response",
  cmd="curl -s {{url}}", ps="Invoke-RestMethod {{url}}", sh="curl -s {{url}}")
E("http_server", ["start a web server here", "serve this folder over http", "local http server", "host files locally",
                   "start the server on port"],
  "Serve the current folder over HTTP on port {{port}}",
  cmd="python -m http.server {{port}}", ps="python -m http.server {{port}}", sh="python3 -m http.server {{port}}",
  d={"port": "8000"})
E("wifi_list", ["available wifi networks", "scan wifi", "show nearby wireless networks"],
  "List nearby Wi-Fi networks",
  cmd="netsh wlan show networks", ps="netsh wlan show networks", sh="nmcli dev wifi")
E("wifi_profiles", ["saved wifi networks", "wifi profiles", "networks i have connected to"],
  "List saved Wi-Fi profiles",
  cmd="netsh wlan show profiles", ps="netsh wlan show profiles", sh="nmcli connection show")
E("wifi_pass", ["show wifi password", "what is the wifi password", "reveal saved wifi key"],
  "Show the saved password for Wi-Fi network {{name}}",
  cmd="netsh wlan show profile name=\"{{name}}\" key=clear", ps="netsh wlan show profile name=\"{{name}}\" key=clear")
E("flushdns", ["flush dns cache", "clear dns", "reset dns cache"],
  "Flush the DNS resolver cache",
  cmd="ipconfig /flushdns", ps="Clear-DnsClientCache", sh="sudo resolvectl flush-caches")
E("adapters", ["network adapters", "network interfaces", "list nics", "ipconfig all"],
  "Show network adapters and their details",
  cmd="ipconfig /all", ps="Get-NetAdapter", sh="ip link")
E("hosts", ["edit hosts file", "open hosts file"],
  "Open the hosts file in an editor (needs admin to save)",
  cmd="notepad C:\\Windows\\System32\\drivers\\etc\\hosts", ps="notepad C:\\Windows\\System32\\drivers\\etc\\hosts",
  sh="sudo nano /etc/hosts")
E("ssh", ["ssh into server", "connect to remote machine", "remote login"],
  "Open an SSH session to {{user}}@{{host}}",
  cmd="ssh {{user}}@{{host}}", ps="ssh {{user}}@{{host}}", sh="ssh {{user}}@{{host}}",
  rx=[r"(?P<user>[\w.-]+)@(?P<host>[\w.-]+)"])
E("scp", ["copy file to remote server", "scp", "upload file over ssh"],
  "Copy {{file}} to {{user}}@{{host}}:~",
  cmd="scp {{file}} {{user}}@{{host}}:~", ps="scp {{file}} {{user}}@{{host}}:~", sh="scp {{file}} {{user}}@{{host}}:~",
  rx=[r"(?P<user>[\w.-]+)@(?P<host>[\w.-]+)"])
E("sshkey", ["generate ssh key", "create new ssh key pair", "ssh-keygen"],
  "Generate a new ed25519 SSH key pair",
  cmd="ssh-keygen -t ed25519", ps="ssh-keygen -t ed25519", sh="ssh-keygen -t ed25519")
E("sshkey_show", ["show my ssh public key", "print ssh key", "copy public key"],
  "Print your SSH public key",
  cmd="type %USERPROFILE%\\.ssh\\id_ed25519.pub", ps="Get-Content ~\\.ssh\\id_ed25519.pub", sh="cat ~/.ssh/id_ed25519.pub")
E("weather", ["weather", "what's the weather like", "weather forecast"],
  "Show the weather forecast {{city}}",
  cmd="curl wttr.in/{{city}}", ps="(Invoke-WebRequest wttr.in/{{city}} -UserAgent curl).Content", sh="curl wttr.in/{{city}}")

# ---------------------------------------------------------------- system
E("sysinfo", ["system information", "computer specs", "about this pc", "hardware info", "uname"],
  "Show system information",
  cmd="systeminfo", ps="Get-ComputerInfo | Select-Object CsName, OsName, OsVersion, CsProcessors, CsTotalPhysicalMemory",
  sh="uname -a")
E("osver", ["windows version", "os version", "which version of windows", "what os am i running"],
  "Show the operating system version",
  cmd="ver", ps="Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber", sh="cat /etc/os-release")
E("uptime", ["uptime", "how long has the computer been on", "last boot time"],
  "Show how long the system has been running",
  ps="(Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime", sh="uptime -p")
E("mem", ["memory usage", "how much ram is free", "ram usage", "available memory"],
  "Show total and free physical memory",
  ps="Get-CimInstance Win32_OperatingSystem | Select-Object @{n='TotalGB';e={[math]::Round($_.TotalVisibleMemorySize/1MB,1)}}, @{n='FreeGB';e={[math]::Round($_.FreePhysicalMemory/1MB,1)}}",
  sh="free -h")
E("cpu", ["cpu info", "what processor do i have", "number of cores"],
  "Show CPU model and core counts",
  ps="Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors", sh="lscpu")
E("gpu", ["gpu info", "graphics card", "what video card do i have"],
  "Show the graphics card(s)",
  ps="Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion", sh="lspci | grep -i vga")
E("battery", ["battery status", "battery level", "how much battery left", "battery report"],
  "Show battery charge level",
  ps="Get-CimInstance Win32_Battery | Select-Object EstimatedChargeRemaining, BatteryStatus",
  sh="cat /sys/class/power_supply/BAT*/capacity")
E("hostname", ["computer name", "hostname", "what is this machine called"],
  "Print this computer's name",
  cmd="hostname", ps="hostname", sh="hostname")
E("whoami", ["who am i", "current user", "which user am i logged in as", "whoami"],
  "Print the current user name",
  cmd="whoami", ps="whoami", sh="whoami")
E("whoami_host", ["my username and computer name", "who and where am i", "user and hostname"],
  "Print the current user and computer name",
  cmd="echo %USERNAME%@%COMPUTERNAME%", ps="\"$env:USERNAME@$env:COMPUTERNAME\"", sh="echo \"$USER@$(hostname)\"")
E("kill_all_name", ["kill all processes with this name", "stop every instance of a program", "close all instances of"],
  "Force-kill every running {{proc}} process",
  cmd="taskkill /im {{proc}}.exe /f /t", ps="Get-Process {{proc}} -ErrorAction SilentlyContinue | Stop-Process -Force",
  sh="pkill -9 -f {{proc}}", danger=True)
E("env_find", ["environment variables containing", "find env var by name", "search environment variables",
                "show env vars containing",
                "list environment variables that contain"],
  "List environment variables whose name or value contains \"{{pattern}}\"",
  cmd="set | findstr /i {{pattern}}", ps="Get-ChildItem Env: | Where-Object { $_.Name -like '*{{pattern}}*' -or $_.Value -like '*{{pattern}}*' }",
  sh="env | grep -i '{{pattern}}'")
E("git_mylog", ["my commits", "commits by me", "what did i commit", "last commits made by me", "my recent git commits"],
  "Show your last {{n}} commits",
  cmd="git log --oneline -n {{n}} --author=\"%USERNAME%\"", ps="git log --oneline -n {{n}} --author=\"$(git config user.name)\"",
  sh="git log --oneline -n {{n}} --author=\"$(git config user.name)\"", tags="git")
E("users", ["list users", "user accounts on this computer", "local users"],
  "List local user accounts",
  cmd="net user", ps="Get-LocalUser", sh="cut -d: -f1 /etc/passwd")
E("date", ["current date and time", "what time is it", "today's date", "date"],
  "Show the current date and time",
  cmd="echo %date% %time%", ps="Get-Date", sh="date")
E("env", ["list environment variables", "show all env vars", "printenv"],
  "List all environment variables",
  cmd="set", ps="Get-ChildItem Env: | Sort-Object Name", sh="printenv | sort")
E("env_get", ["value of environment variable", "print env var", "echo variable", "show variable"],
  "Print the value of environment variable {{var}}",
  cmd="echo %{{var}}%", ps="$env:{{var}}", sh="echo \"${{var}}\"")
E("env_set", ["set environment variable", "define env var for this session", "export variable",
                "set env var to value", "set variable to"],
  "Set environment variable {{var}} to \"{{value}}\" for this session",
  cmd="set {{var}}={{value}}", ps="$env:{{var}} = '{{value}}'", sh="export {{var}}='{{value}}'",
  rx=[r"(?:set|export|define)\s+(?:env(?:ironment)?\s+)?(?:var(?:iable)?\s+)?(?P<var>[A-Za-z_]\w*)\s*(?:=|to|as)\s*['\"]?(?P<value>[^'\"]+)['\"]?"])
E("path_show", ["show path", "print the path variable", "list folders in path"],
  "Print each folder on PATH, one per line",
  cmd="echo %PATH:;=&echo.%", ps="$env:Path -split ';'", sh="echo \"$PATH\" | tr ':' '\\n'")
E("path_add", ["add folder to path permanently", "append directory to path", "add to system path"],
  "Permanently add {{target}} to your user PATH",
  ps="[Environment]::SetEnvironmentVariable('Path', [Environment]::GetEnvironmentVariable('Path','User') + ';{{target}}', 'User')",
  sh="echo 'export PATH=\"$PATH:{{target}}\"' >> ~/.bashrc")
E("which", ["where is program installed", "which executable", "find location of command", "path of program"],
  "Show where the {{name}} executable lives",
  cmd="where {{name}}", ps="Get-Command {{name}} | Select-Object -ExpandProperty Source", sh="which {{name}}")
E("version_of", ["version of program", "check installed version", "what version of tool", "tool version",
                 "which version is installed", "program version number"],
  "Print the installed version of {{name}}",
  cmd="{{name}} --version", ps="{{name}} --version", sh="{{name}} --version",
  rx=[r"version\s+of\s+(?P<name>[A-Za-z][\w.+-]*)",
      r"\b(?P<name>(?!(?:what|which|the|check|show|my|installed|current|get|find|tell|latest|its|this|that)\b)"
      r"[A-Za-z][\w.+-]*)\s+(?:--?)?(?:version|ver)\b"])
E("shutdown", ["shut down the computer", "turn off pc", "power off now"],
  "Shut down the computer immediately",
  cmd="shutdown /s /t 0", ps="Stop-Computer", sh="sudo shutdown now", danger=True)
E("restart", ["restart the computer", "reboot", "restart pc now"],
  "Restart the computer immediately",
  cmd="shutdown /r /t 0", ps="Restart-Computer", sh="sudo reboot", danger=True)
E("shutdown_timer", ["shut down in minutes", "schedule shutdown", "turn off computer after time"],
  "Schedule a shutdown in {{secs}} seconds",
  cmd="shutdown /s /t {{secs}}", ps="shutdown /s /t {{secs}}", sh="sudo shutdown +{{secs:mins}}", d={"secs": "3600"}, danger=True)
E("shutdown_cancel", ["cancel shutdown", "abort scheduled shutdown"],
  "Cancel a scheduled shutdown",
  cmd="shutdown /a", ps="shutdown /a", sh="sudo shutdown -c")
E("lock", ["lock the screen", "lock computer", "lock pc"],
  "Lock the workstation",
  cmd="rundll32.exe user32.dll,LockWorkStation", ps="rundll32.exe user32.dll,LockWorkStation")
E("sleep_pc", ["put computer to sleep", "suspend pc", "hibernate"],
  "Put the computer to sleep",
  cmd="rundll32.exe powrprof.dll,SetSuspendState 0,1,0", ps="rundll32.exe powrprof.dll,SetSuspendState 0,1,0",
  sh="systemctl suspend")
E("timer", ["start a timer", "set a timer for 5 minutes", "remind me in 10 minutes", "countdown"],
  "Wait {{secs}} seconds, then beep",
  cmd="powershell -NoProfile -c \"Start-Sleep {{secs}}; [console]::beep(880,600)\" && echo time's up!",
  ps="Start-Sleep -Seconds {{secs}}; [console]::beep(880,600); \"time's up!\"",
  sh="sleep {{secs}} && printf '\\a' && echo \"time's up!\"", d={"secs": "300"})
E("wait", ["wait seconds", "sleep for seconds", "pause for a while", "delay"],
  "Wait for {{secs}} seconds",
  cmd="timeout /t {{secs}}", ps="Start-Sleep -Seconds {{secs}}", sh="sleep {{secs}}", d={"secs": "5"})
E("time_cmd", ["measure how long a command takes", "time a command", "benchmark command"],
  "Measure how long `{{text}}` takes to run",
  ps="Measure-Command { {{text}} }", sh="time {{text}}")
E("eventlog", ["recent system errors", "event log errors", "show error logs", "why did my pc crash"],
  "Show the {{n}} most recent system errors",
  ps="Get-WinEvent -FilterHashtable @{LogName='System'; Level=2} -MaxEvents {{n}}", sh="journalctl -p err -n {{n}} --no-pager")
E("recycle", ["empty recycle bin", "clear trash"],
  "Empty the Recycle Bin",
  ps="Clear-RecycleBin -Force", sh="rm -rf ~/.local/share/Trash/*", danger=True)
E("temp_clean", ["clean temp files", "delete temporary files", "free up space from temp folder",
                  "empty the temp folder", "clear temp"],
  "Delete files in your temp folder",
  cmd="del /s /q %TEMP%\\*", ps="Remove-Item $env:TEMP\\* -Recurse -Force -ErrorAction SilentlyContinue",
  sh="rm -rf /tmp/*", danger=True)
E("clip_file", ["copy file contents to clipboard", "put file in clipboard"],
  "Copy the contents of {{file}} to the clipboard",
  cmd="type {{file}} | clip", ps="Get-Content {{file}} -Raw | Set-Clipboard", sh="cat {{file}} | clip.exe")
E("clip_show", ["show clipboard", "paste clipboard contents", "what is in my clipboard"],
  "Print what is on the clipboard",
  ps="Get-Clipboard", sh="powershell.exe -NoProfile -Command Get-Clipboard")
E("clip_pwd", ["copy current path to clipboard", "copy this folder path"],
  "Copy the current directory path to the clipboard",
  cmd="cd | clip", ps="(Get-Location).Path | Set-Clipboard", sh="pwd | clip.exe")
E("installed", ["installed programs", "list installed software", "what apps are installed"],
  "List installed applications",
  cmd="winget list", ps="winget list", sh="apt list --installed")
E("app_install", ["install app", "install program with winget", "get software", "apt install"],
  "Install {{pkg}} with the system package manager",
  cmd="winget install {{pkg}}", ps="winget install {{pkg}}", sh="sudo apt install -y {{pkg}}")
E("app_search", ["search for app to install", "find package in winget", "apt search"],
  "Search the package manager for {{pkg}}",
  cmd="winget search {{pkg}}", ps="winget search {{pkg}}", sh="apt search {{pkg}}")
E("app_upgrade", ["update all apps", "upgrade all software", "apt upgrade", "update everything"],
  "Upgrade all installed packages",
  cmd="winget upgrade --all", ps="winget upgrade --all", sh="sudo apt update && sudo apt upgrade -y")
E("app_uninstall", ["uninstall app", "remove program", "uninstall software"],
  "Uninstall {{pkg}}",
  cmd="winget uninstall {{pkg}}", ps="winget uninstall {{pkg}}", sh="sudo apt remove {{pkg}}", danger=True)
E("control", ["open control panel"], "Open Control Panel", cmd="control", ps="control", sh="control.exe")
E("settings", ["open settings", "windows settings"], "Open Windows Settings",
  cmd="start ms-settings:", ps="Start-Process ms-settings:", sh="explorer.exe ms-settings:")
E("password", ["generate random password", "random string", "make a strong password"],
  "Generate a random {{n}}-character password",
  ps="-join ((48..57) + (65..90) + (97..122) | Get-Random -Count {{n}} | ForEach-Object { [char]$_ })",
  sh="openssl rand -base64 {{n}} | head -c {{n}}; echo", d={"n": "16"})
E("uuid", ["generate uuid", "new guid", "random uuid"],
  "Generate a new random UUID",
  ps="[guid]::NewGuid().Guid", sh="cat /proc/sys/kernel/random/uuid")
E("b64_file", ["base64 encode a file", "file to base64", "encode file as base64"],
  "Base64-encode the contents of {{file}}",
  cmd="certutil -encode {{file}} {{file}}.b64", ps="[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path {{file}})))",
  sh="base64 {{file}}")
E("b64", ["base64 encode text", "encode string as base64"],
  "Base64-encode \"{{text}}\"",
  ps="[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('{{text}}'))", sh="echo -n '{{text}}' | base64")
E("b64d", ["base64 decode", "decode base64 string"],
  "Decode the base64 string {{text}}",
  ps="[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{{text}}'))", sh="echo '{{text}}' | base64 -d")
E("wsl_list", ["list wsl distros", "show linux distributions", "wsl -l"],
  "List installed WSL distributions",
  cmd="wsl -l -v", ps="wsl -l -v", sh="wsl.exe -l -v")
E("wsl_shutdown", ["shutdown wsl", "restart wsl", "stop all linux vms"],
  "Shut down all running WSL distributions",
  cmd="wsl --shutdown", ps="wsl --shutdown", sh="wsl.exe --shutdown")
E("history", ["command history", "previous commands", "what did i run before"],
  "Show your command history", cmd="history", ps="history", sh="history")
E("clear", ["clear the screen", "clean terminal", "cls"], "Clear the screen", cmd="cls", ps="cls", sh="clear")

# ---------------------------------------------------------------- git
G = dict()
def GIT(id, intents, comment, cmd, **kw):
    E(id, intents, comment, cmd=cmd, ps=kw.pop("ps", cmd), sh=kw.pop("sh", cmd), tags="git", **kw)

GIT("git_init_commit", ["initialize git and commit everything", "make this a repo and commit", "first commit"],
    "Start a repository here and commit everything in it",
    'git init && git add -A && git commit -m "first commit"',
    ps='git init; git add -A; git commit -m "first commit"', rx=[])
GIT("git_config_show", ["show my git config", "list git settings", "what is my git username"],
    "Show your git settings", "git config --list --show-origin")
GIT("gitignore", ["create a .gitignore", "make a gitignore file", "ignore node_modules and venv"],
    "Create a .gitignore for the usual build and environment folders",
    "(echo .venv/& echo __pycache__/& echo node_modules/& echo .env& echo *.log& echo dist/& echo build/)> .gitignore",
    ps="Set-Content .gitignore '.venv/', '__pycache__/', 'node_modules/', '.env', '*.log', 'dist/', 'build/'",
    sh="printf '%s\\n' .venv/ __pycache__/ node_modules/ .env '*.log' dist/ build/ > .gitignore")
GIT("git_status", ["git status", "what changed in the repo", "show modified files", "uncommitted changes"],
    "Show the working tree status", "git status")
GIT("git_init", ["initialize git repository", "git init", "start a new repo", "make this a git repo"],
    "Create a new Git repository here", "git init")
GIT("git_add", ["stage all changes", "git add everything", "add all files to git"],
    "Stage all changes (new, modified, deleted)", "git add -A")
GIT("git_add_file", ["stage file", "git add file", "add file to staging"],
    "Stage {{file}}", "git add {{file}}")
GIT("git_commit", ["commit with message", "git commit", "save changes to git", "commit changes saying"],
    "Commit staged changes with message \"{{msg}}\"", "git commit -m \"{{msg}}\"",
    rx=[r"(?:message|saying|msg|that says|called|titled)\s+['\"]?(?P<msg>.+?)['\"]?$"])
GIT("git_commit_all", ["add and commit everything", "commit all changes", "stage and commit",
                        "commit everything with message"],
    "Stage everything and commit with message \"{{msg}}\"", "git add -A && git commit -m \"{{msg}}\"",
    ps="git add -A; git commit -m \"{{msg}}\"",
    rx=[r"(?:message|saying|msg|that says|called|titled)\s+['\"]?(?P<msg>.+?)['\"]?$"])
GIT("git_push", ["push to remote", "git push", "upload commits", "push changes"],
    "Push commits to the remote", "git push")
GIT("git_push_new", ["push new branch to origin", "push and set upstream", "publish branch"],
    "Push the current branch and set its upstream", "git push -u origin HEAD")
GIT("git_pull", ["pull latest changes", "git pull", "update from remote", "sync with remote"],
    "Pull and merge the latest changes from the remote", "git pull")
GIT("git_fetch", ["git fetch", "fetch all remotes", "download remote changes without merging"],
    "Fetch all remotes and prune deleted branches", "git fetch --all --prune")
GIT("git_clone", ["clone repository", "git clone", "download repo", "clone from github"],
    "Clone the repository at {{url}}", "git clone {{url}}")
GIT("git_log", ["git log", "commit history", "recent commits", "show last commits"],
    "Show the last {{n}} commits, one per line", "git log --oneline -n {{n}}")
GIT("git_graph", ["git log graph", "branch graph", "visualize commit history"],
    "Show the commit graph for all branches", "git log --oneline --graph --all --decorate -n 40")
GIT("git_branches", ["list branches", "git branch", "show all branches"],
    "List local and remote branches", "git branch -a")
GIT("git_current", ["current branch", "which branch am i on"],
    "Print the current branch name", "git branch --show-current")
GIT("git_newbranch", ["create new branch", "make a branch and switch to it", "checkout new branch"],
    "Create branch {{branch}} and switch to it", "git checkout -b {{branch}}",
    rx=[r"branch\s+(?:called|named)?\s*['\"]?(?P<branch>[\w./-]+)"])
GIT("git_switch", ["switch branch", "checkout branch", "go to branch", "change branch"],
    "Switch to branch {{branch}}", "git switch {{branch}}",
    rx=[r"(?:to|branch)\s+(?:called|named)?\s*['\"]?(?P<branch>[\w./-]+)['\"]?$"])
GIT("git_delbranch", ["delete branch", "remove git branch"],
    "Delete local branch {{branch}}", "git branch -d {{branch}}",
    rx=[r"branch\s+(?:called|named)?\s*['\"]?(?P<branch>[\w./-]+)"], danger=True)
GIT("git_merge", ["merge branch", "git merge", "merge into current branch"],
    "Merge {{branch}} into the current branch", "git merge {{branch}}",
    rx=[r"merge\s+(?:branch\s+)?['\"]?(?P<branch>[\w./-]+)"])
GIT("git_diff", ["git diff", "show changes", "what did i change", "unstaged changes"],
    "Show unstaged changes", "git diff")
GIT("git_diff_staged", ["staged diff", "show staged changes", "diff cached"],
    "Show changes staged for commit", "git diff --staged")
GIT("git_undo_commit", ["undo last commit", "uncommit but keep changes", "reset last commit soft"],
    "Undo the last commit but keep its changes staged", "git reset --soft HEAD~1")
GIT("git_amend", ["amend last commit", "add to previous commit", "fix last commit"],
    "Amend the last commit with the currently staged changes", "git commit --amend --no-edit")
GIT("git_restore", ["discard changes to file", "revert file to last commit", "undo edits in file"],
    "Discard uncommitted changes to {{file}}", "git restore {{file}}", danger=True)
GIT("git_unstage", ["unstage file", "remove file from staging"],
    "Unstage {{file}} (keep the changes)", "git restore --staged {{file}}")
GIT("git_reset_hard", ["discard all local changes", "reset hard", "throw away everything uncommitted"],
    "Throw away ALL uncommitted changes", "git reset --hard", danger=True)
GIT("git_clean", ["remove untracked files", "git clean", "delete files not in git"],
    "Delete all untracked files and folders", "git clean -fd", danger=True)
GIT("git_stash", ["stash changes", "git stash", "save work temporarily"],
    "Stash uncommitted changes", "git stash")
GIT("git_stash_pop", ["apply stash", "stash pop", "restore stashed changes"],
    "Re-apply the most recent stash", "git stash pop")
GIT("git_remote", ["show remotes", "git remote url", "where does this repo push", "show remote url"],
    "List configured remotes", "git remote -v")
GIT("git_remote_add", ["add remote origin", "set remote url", "connect repo to github"],
    "Add {{url}} as remote origin", "git remote add origin {{url}}")
GIT("git_blame", ["who changed this file", "git blame", "who wrote this line"],
    "Show who last changed each line of {{file}}", "git blame {{file}}")
GIT("git_show", ["show last commit", "details of latest commit", "git show"],
    "Show the latest commit and the files it touched", "git show --stat")
GIT("git_filelog", ["history of a file", "commits that changed file", "file log"],
    "Show the change history of {{file}}", "git log --follow -p -- {{file}}")
GIT("git_contrib", ["contributors", "who committed most", "git shortlog"],
    "List contributors by number of commits", "git shortlog -sn")
GIT("git_tag", ["list tags", "git tags", "show releases"], "List tags", "git tag")
GIT("git_tag_new", ["create a tag", "tag this release", "make a version tag"], "Tag the current commit as {{name}}",
    "git tag {{name}}", rx=[r"\btag\s+(?:called\s+|named\s+)?(?P<name>v?\d[\w.-]*|[\w.-]+\d[\w.-]*)"])
GIT("git_push_tags", ["push the tag", "push tags", "publish tags to remote"], "Push your tags to the remote",
    "git push --tags")
GIT("git_rebase", ["rebase on main", "rebase onto branch", "git rebase"], "Replay your commits on top of {{branch}}",
    "git rebase {{branch}}", rx=[r"\brebase\s+(?:on(?:to)?\s+)?(?:the\s+)?(?P<branch>[\w./-]+)"])
GIT("git_cherry", ["cherry pick a commit", "git cherry-pick", "apply commit from another branch"],
    "Apply commit {{name}} onto this branch", "git cherry-pick {{name}}",
    rx=[r"\bcherry[\s-]?pick\s+(?P<name>[0-9a-f]{5,40})\b"])
GIT("git_restore_all", ["discard my changes", "throw away local changes", "undo uncommitted edits"],
    "Discard uncommitted changes to tracked files (keeps untracked ones)", "git restore .", danger=True)
GIT("git_config", ["set git username", "configure git name", "git config user"],
    "Set your global Git user name to \"{{name}}\"", "git config --global user.name \"{{name}}\"")
GIT("git_ignore", ["ignore file in git", "add to gitignore"],
    "Add {{name}} to .gitignore", "echo {{name}}>> .gitignore", sh="echo '{{name}}' >> .gitignore",
    ps="Add-Content .gitignore '{{name}}'")

# ---------------------------------------------------------------- dev tools
E("venv", ["create python virtual environment", "make a venv", "new virtualenv", "set up a virtual environment"],
  "Create a Python virtual environment in .venv",
  cmd="python -m venv .venv", ps="python -m venv .venv", sh="python3 -m venv .venv")
E("spring_new", ["spring boot app", "new spring project", "create spring boot application"],
  "Open Spring Initializr to generate a Spring Boot project",
  cmd="start \"\" https://start.spring.io", ps="Start-Process https://start.spring.io", sh="explorer.exe https://start.spring.io")
E("py_project", ["create a python project", "start a new python project", "set up a python project",
                  "new python app"],
  "New Python project {{proj}}: folder, .venv, main.py and requirements.txt",
  cmd="mkdir {{proj}} && cd {{proj}} && python -m venv .venv && type nul > main.py && type nul > requirements.txt",
  ps="New-Item -ItemType Directory -Path {{proj}}; cd {{proj}}; python -m venv .venv; New-Item main.py, requirements.txt",
  sh="mkdir -p {{proj}} && cd {{proj}} && python3 -m venv .venv && touch main.py requirements.txt",
  rx=[r"\b(?:called|named)\s+(?P<proj>[\w.-]+)"])
E("venv_on", ["activate virtual environment", "activate venv", "use the venv"],
  "Activate the .venv virtual environment",
  cmd=".venv\\Scripts\\activate.bat", ps=".\\.venv\\Scripts\\Activate.ps1", sh="source .venv/bin/activate")
E("pip_install", ["install python package", "pip install", "add python library", "install module",
                   "install a package with pip", "install library"],
  "Install the Python package(s) {{pkg}}",
  cmd="pip install {{pkg}}", ps="pip install {{pkg}}", sh="python3 -m pip install {{pkg}}")
E("pip_req", ["install requirements", "pip install requirements.txt", "install dependencies from requirements"],
  "Install everything listed in requirements.txt",
  cmd="pip install -r requirements.txt", ps="pip install -r requirements.txt", sh="python3 -m pip install -r requirements.txt")
E("pip_freeze", ["save requirements", "freeze dependencies", "generate requirements.txt"],
  "Write installed package versions to requirements.txt",
  cmd="pip freeze > requirements.txt", ps="pip freeze | Out-File -Encoding utf8 requirements.txt", sh="python3 -m pip freeze > requirements.txt")
E("pip_list", ["list python packages", "pip list", "installed python libraries"],
  "List installed Python packages", cmd="pip list", ps="pip list", sh="python3 -m pip list")
E("pip_upgrade", ["upgrade python package", "update pip package"],
  "Upgrade {{pkg}} to the latest version",
  cmd="pip install --upgrade {{pkg}}", ps="pip install --upgrade {{pkg}}", sh="python3 -m pip install --upgrade {{pkg}}")
E("py_bg", ["run python script in the background", "run my script in the background", "start script detached",
             "keep it running in background"],
  "Run {{file}} in the background",
  cmd="start /b python {{file}}", ps="Start-Process python {{file}} -WindowStyle Hidden",
  sh="nohup python3 {{file}} > out.log 2>&1 &")
E("pip_self", ["upgrade pip", "update pip itself", "pip is outdated", "latest pip"],
  "Upgrade pip itself", cmd="python -m pip install --upgrade pip", ps="python -m pip install --upgrade pip",
  sh="python3 -m pip install --upgrade pip")
E("pip_uninstall", ["uninstall python package", "pip uninstall", "remove python library"],
  "Uninstall the Python package {{pkg}}",
  cmd="pip uninstall -y {{pkg}}", ps="pip uninstall -y {{pkg}}", sh="python3 -m pip uninstall -y {{pkg}}")
E("py_run", ["run python script", "execute python file", "python run", "run this py file", "run the script",
            "start python program", "launch the python app", "run my python program"],
  "Run the Python script {{file}}",
  cmd="python {{file}}", ps="python {{file}}", sh="python3 {{file}}")
E("py_repl", ["open python shell", "python interpreter", "python repl"],
  "Start an interactive Python shell", cmd="python", ps="python", sh="python3")
E("npm_install", ["npm install", "install node dependencies", "install packages from package.json"],
  "Install Node dependencies from package.json", cmd="npm install", ps="npm install", sh="npm install")
E("npm_add", ["install npm package", "add node module", "npm install package"],
  "Install the npm package(s) {{pkg}}", cmd="npm install {{pkg}}", ps="npm install {{pkg}}", sh="npm install {{pkg}}")
E("npm_run", ["npm run script", "start dev server", "run the app", "npm start", "run build"],
  "Run the npm script \"{{script}}\"", cmd="npm run {{script}}", ps="npm run {{script}}", sh="npm run {{script}}",
  rx=[r"npm run\s+(?P<script>[\w:-]+)", r"\b(?P<script>dev|build|test|lint|preview)\b", r"\b(?P<script>start)\b"])
E("npm_remove", ["uninstall npm package", "remove node module", "npm uninstall"],
  "Uninstall the npm package(s) {{pkg}}", cmd="npm uninstall {{pkg}}", ps="npm uninstall {{pkg}}", sh="npm uninstall {{pkg}}")
E("npm_audit", ["npm audit fix", "fix vulnerabilities", "security audit of node packages", "audit fix"],
  "Fix known vulnerabilities in your npm dependencies", cmd="npm audit fix", ps="npm audit fix", sh="npm audit fix")
E("npm_update", ["update npm packages", "update node dependencies", "upgrade all packages", "npm update"],
  "Update dependencies to the newest versions package.json allows", cmd="npm update", ps="npm update", sh="npm update")
E("npm_prod", ["run in production mode", "start in production", "production build and start"],
  "Start the app with NODE_ENV=production", cmd="set NODE_ENV=production&& npm start",
  ps="$env:NODE_ENV='production'; npm start", sh="NODE_ENV=production npm start")
E("npm_outdated", ["outdated packages", "which packages are outdated", "npm outdated"],
  "List dependencies that have newer versions", cmd="npm outdated", ps="npm outdated", sh="npm outdated")
E("npm_add_dev", ["install as dev dependency", "add a dev dependency", "npm install -D", "save dev"],
  "Install {{pkg}} as a development dependency", cmd="npm install -D {{pkg}}", ps="npm install -D {{pkg}}",
  sh="npm install -D {{pkg}}",
  rx=[r"\b(?:install|add)\s+(?P<pkg>[\w@/.-]+(?:\s+[\w@/.-]+)*?)\s+(?:as\s+(?:a\s+)?)?dev(?:elopment)?(?:\s+dep\w*)?\b"])
E("node_lint", ["lint javascript", "eslint", "lint the node project", "check js code style"],
  "Lint the project with ESLint", cmd="npx eslint .", ps="npx eslint .", sh="npx eslint .")
E("next_new", ["create next app", "new next.js project", "start a nextjs app"],
  "Create a Next.js app in {{name}}", cmd="npx create-next-app@latest {{name}}",
  ps="npx create-next-app@latest {{name}}", sh="npx create-next-app@latest {{name}}",
  rx=[r"\b(?:called|named)\s+(?P<name>[\w.-]+)"])
E("node_run", ["run javascript file", "node script", "execute js file", "start node program"],
  "Run {{file}} with Node.js", cmd="node {{file}}", ps="node {{file}}", sh="node {{file}}")
# ---------------------------------------------------------------- C / C++
E("cpp_compile", ["compile c++ file", "g++ compile", "build cpp file", "compile the cpp program", "compile c plus plus",
                  "g++ build", "compile with g++", "make an exe from cpp"],
  "Compile {{file}} with g++ into {{file:stem}}",
  cmd="g++ -std=c++17 -Wall -g {{file}} -o {{file:stem}}.exe", ps="g++ -std=c++17 -Wall -g {{file}} -o {{file:stem}}.exe",
  sh="g++ -std=c++17 -Wall -g {{file}} -o {{file:stem}}", tags="cpp gpp cxx gnu compiler")
E("cpp_run", ["compile and run c++", "run cpp file", "run my c++ program", "build and run cpp", "execute c++ code",
              "g++ compile and run", "start c++ program"],
  "Compile {{file}} with g++, then run it",
  cmd="g++ -std=c++17 -Wall -g {{file}} -o {{file:stem}}.exe && .\\{{file:stem}}.exe",
  ps="g++ -std=c++17 -Wall -g {{file}} -o {{file:stem}}.exe; if ($?) { .\\{{file:stem}}.exe }",
  sh="g++ -std=c++17 -Wall -g {{file}} -o {{file:stem}} && ./{{file:stem}}", tags="cpp gpp cxx")
E("c_compile", ["compile c file", "gcc compile", "build c program", "compile with gcc", "compile the c code"],
  "Compile {{file}} with gcc into {{file:stem}}",
  cmd="gcc -Wall -g {{file}} -o {{file:stem}}.exe", ps="gcc -Wall -g {{file}} -o {{file:stem}}.exe",
  sh="gcc -Wall -g {{file}} -o {{file:stem}}", tags="gnu compiler")
E("c_run", ["compile and run c", "run c file", "run my c program", "gcc compile and run", "execute c code"],
  "Compile {{file}} with gcc, then run it",
  cmd="gcc -Wall -g {{file}} -o {{file:stem}}.exe && .\\{{file:stem}}.exe",
  ps="gcc -Wall -g {{file}} -o {{file:stem}}.exe; if ($?) { .\\{{file:stem}}.exe }",
  sh="gcc -Wall -g {{file}} -o {{file:stem}} && ./{{file:stem}}")
E("cmake_build", ["cmake build", "configure and build with cmake", "build the cmake project", "cmake compile"],
  "Configure into ./build with CMake, then build",
  cmd="cmake -S . -B build && cmake --build build", ps="cmake -S . -B build; if ($?) { cmake --build build }",
  sh="cmake -S . -B build && cmake --build build")
E("make_run", ["run make", "make build", "build with make", "run the makefile"],
  "Build the default target of the Makefile", cmd="make", ps="make", sh="make")
# ---------------------------------------------------------------- languages: one block per toolchain
def ALL(c):
    return {"cmd": c, "ps": c, "sh": c}


# ---- Python (extras on top of venv / pip / py_run)
E("py_test", ["run python tests", "pytest", "run pytest", "test the python code", "run the test suite with pytest"],
  "Run the tests with pytest", cmd="python -m pytest", ps="python -m pytest", sh="python3 -m pytest", tags="python")
E("py_unittest", ["run unittest", "python unittest discover", "run unit tests with unittest"],
  "Discover and run unittest tests", cmd="python -m unittest discover", ps="python -m unittest discover",
  sh="python3 -m unittest discover", tags="python")
E("py_module", ["run python module", "python -m module", "run a module with python"],
  "Run the Python module {{name}}", cmd="python -m {{name}}", ps="python -m {{name}}", sh="python3 -m {{name}}",
  rx=[r"-m\s+(?P<name>[\w.]+)", r"module\s+(?P<name>[\w.]+)"], tags="python")
E("py_fmt", ["format python code", "black format", "run black", "auto format python files"],
  "Format every Python file with black", cmd="python -m black .", ps="python -m black .", sh="python3 -m black .", tags="python")
E("py_lint", ["lint python code", "run ruff", "check python code style", "python linter"],
  "Lint the Python code with ruff", cmd="python -m ruff check .", ps="python -m ruff check .", sh="python3 -m ruff check .", tags="python")
E("py_types", ["type check python", "run mypy", "python type checker"],
  "Type-check the Python code with mypy", cmd="python -m mypy .", ps="python -m mypy .", sh="python3 -m mypy .", tags="python")
E("find_empty_dirs", ["find empty folders", "list empty directories", "which folders are empty"],
  "List empty folders under {{path}}",
  ps="Get-ChildItem {{path}} -Recurse -Directory | Where-Object { -not (Get-ChildItem $_.FullName -Force) } | Select-Object -ExpandProperty FullName",
  sh="find {{path}} -type d -empty")
E("py_exe", ["make exe from python script", "pyinstaller", "package python script as executable", "build python exe",
             "compile python to exe"],
  "Bundle {{file}} into a single executable with PyInstaller", **ALL("pyinstaller --onefile {{file}}"), tags="python")
E("py_debug", ["debug python script", "python debugger", "run with pdb", "step through python code"],
  "Run {{file}} under the Python debugger (pdb)", cmd="python -m pdb {{file}}", ps="python -m pdb {{file}}",
  sh="python3 -m pdb {{file}}", tags="python")
E("py_check", ["check python syntax", "compile python file", "does my python file have syntax errors"],
  "Check {{file}} for syntax errors without running it", cmd="python -m py_compile {{file}}",
  ps="python -m py_compile {{file}}", sh="python3 -m py_compile {{file}}", tags="python")
E("py_jupyter", ["start jupyter", "open jupyter notebook", "jupyter lab", "launch notebook server"],
  "Start JupyterLab in this folder", **ALL("jupyter lab"), tags="python")
E("py_serve_django", ["run django server", "django runserver", "start django"],
  "Start the Django development server", cmd="python manage.py runserver", ps="python manage.py runserver",
  sh="python3 manage.py runserver", tags="python")
E("py_uvicorn", ["run fastapi app", "start uvicorn", "uvicorn reload"],
  "Serve the FastAPI app in {{file:stem}} with auto-reload", **ALL("uvicorn {{file:stem}}:app --reload"), tags="python")

# ---- Go
E("go_run_file", ["run go file", "go run file", "run main.go", "execute go program", "run my go program", "start go program",
                  "run golang file"],
  "Compile and run {{file}}", **ALL("go run {{file}}"), tags="golang")
E("go_run", ["run go project", "go run .", "run the go module", "run this go app"],
  "Build and run the Go package in this folder", **ALL("go run ."), tags="golang")
E("go_build", ["build go program", "go build", "compile go code", "make go executable", "compile golang"],
  "Build the Go package in this folder into an executable", **ALL("go build ."), tags="golang")
E("go_build_file", ["build go file", "compile main.go", "go build file"],
  "Compile {{file}} into an executable", **ALL("go build {{file}}"), tags="golang")
E("go_test", ["run go tests", "go test", "test the go code", "run golang tests"],
  "Run every Go test in this module", **ALL("go test ./..."), tags="golang")
E("go_cover", ["go test coverage", "go coverage", "test coverage for go"],
  "Run the Go tests and show coverage", **ALL("go test -cover ./..."), tags="golang")
E("go_mod_init", ["go mod init", "start a new go project", "init go module", "create go module", "new golang project"],
  "Create a new Go module named {{name}}", **ALL("go mod init {{name}}"), tags="golang",
  rx=[r"go mod init\s+(?P<name>\S+)", r"(?:called|named)\s+(?P<name>[\w.\-/]+)"])
E("go_tidy", ["go mod tidy", "clean go dependencies", "fix go modules", "install go dependencies"],
  "Add missing and remove unused Go modules", **ALL("go mod tidy"), tags="golang")
E("go_get", ["go get package", "add go dependency", "install go package", "add golang module"],
  "Add the Go module {{pkg}} to this project", **ALL("go get {{pkg}}"), tags="golang",
  rx=[r"go get\s+(?P<pkg>\S+)", r"(?:dependency|package|module)\s+(?P<pkg>[\w.\-]+/\S+)"])
E("go_install", ["go install tool", "install go binary", "install a go command line tool"],
  "Install the Go tool {{pkg}}", **ALL("go install {{pkg}}@latest"), tags="golang",
  rx=[r"go install\s+(?P<pkg>[^\s@]+)"])
E("go_fmt", ["format go code", "go fmt", "gofmt", "format golang files"],
  "Format every Go file", **ALL("go fmt ./..."), tags="golang")
E("go_vet", ["go vet", "lint go code", "check go code for mistakes"],
  "Report likely mistakes in the Go code", **ALL("go vet ./..."), tags="golang")
E("go_version", ["go version", "which go version", "golang version", "check go version"],
  "Print the installed Go version", **ALL("go version"), tags="golang")
E("go_env", ["go env", "show go environment", "gopath"],
  "Show Go's environment settings", **ALL("go env"), tags="golang")
E("go_cross", ["build go for linux", "cross compile go", "go build for linux"],
  "Cross-compile the Go package for Linux (amd64)",
  cmd="set GOOS=linux&& set GOARCH=amd64&& go build .", ps="$env:GOOS='linux'; $env:GOARCH='amd64'; go build .",
  sh="GOOS=linux GOARCH=amd64 go build .", tags="golang")

# ---- Java / JVM
E("java_run", ["run java file", "compile and run java", "run my java program", "execute java code", "start java program",
               "javac and java", "build and run java"],
  "Compile {{file}} with javac, then run it", cmd="javac {{file}} && java {{file:stem}}",
  ps="javac {{file}}; if ($?) { java {{file:stem}} }", sh="javac {{file}} && java {{file:stem}}", tags="jdk")
E("java_compile", ["compile java file", "javac", "compile java code", "build java class"],
  "Compile {{file}} into a .class file", **ALL("javac {{file}}"), tags="jdk")
E("java_source", ["run java source file directly", "java single file", "run java without javac"],
  "Run {{file}} straight from source (Java 11+)", **ALL("java {{file}}"), tags="jdk")
E("java_compile_all", ["compile all java files", "javac every java file", "build all java sources"],
  "Compile every .java file into ./out",
  cmd="dir /s /b *.java > sources.txt && javac -d out @sources.txt",
  ps="javac -d out (Get-ChildItem -Recurse -Filter *.java).FullName", sh="javac -d out $(find . -name '*.java')", tags="jdk")
E("java_jar", ["run jar file", "java -jar", "execute jar", "start the jar"],
  "Run the jar {{file}}", **ALL("java -jar {{file}}"), tags="jdk")
E("java_version", ["java version", "which java version", "jdk version", "check java version"],
  "Print the installed Java version", **ALL("java -version"), tags="jdk")
E("mvn_package", ["maven build", "mvn package", "build the jar with maven", "maven compile"],
  "Build the project with Maven", **ALL("mvn package"), tags="maven java")
E("mvn_test", ["maven test", "mvn test", "run java tests with maven"],
  "Run the Maven tests", **ALL("mvn test"), tags="maven java")
E("mvn_install", ["mvn clean install", "maven clean build", "maven install dependencies"],
  "Clean, build, test and install the project", **ALL("mvn clean install"), tags="maven java")
E("mvn_new", ["new maven project", "create java project with maven", "maven archetype", "start a new java project"],
  "Create a new Maven project named {{name}}",
  **ALL('mvn archetype:generate "-DgroupId=com.example" "-DartifactId={{name}}" '
        '"-DarchetypeArtifactId=maven-archetype-quickstart" "-DinteractiveMode=false"'), tags="maven java")
E("gradle_build", ["gradle build", "build with gradle", "build java project with gradle"],
  "Build the project with Gradle", **ALL("gradle build"), tags="java")
E("gradle_test", ["gradle test", "run gradle tests"], "Run the Gradle tests", **ALL("gradle test"), tags="java")
E("gradle_run", ["gradle run", "run the app with gradle"], "Run the application with Gradle", **ALL("gradle run"), tags="java")
E("gradle_init", ["gradle init", "new gradle project", "create a gradle project"],
  "Create a new Gradle project here", **ALL("gradle init"), tags="java")
E("kotlin_run", ["run kotlin file", "compile and run kotlin", "kotlinc"],
  "Compile {{file}} with kotlinc, then run the jar",
  cmd="kotlinc {{file}} -include-runtime -d {{file:stem}}.jar && java -jar {{file:stem}}.jar",
  ps="kotlinc {{file}} -include-runtime -d {{file:stem}}.jar; if ($?) { java -jar {{file:stem}}.jar }",
  sh="kotlinc {{file}} -include-runtime -d {{file:stem}}.jar && java -jar {{file:stem}}.jar")

# ---- C / C++ extras
E("cpp_compile_all", ["compile all cpp files", "build every c++ file", "g++ all files", "link all cpp files together"],
  "Compile every .cpp file here into main",
  cmd="g++ -std=c++17 -Wall -g *.cpp -o main.exe", ps="g++ -std=c++17 -Wall -g (Get-ChildItem *.cpp).Name -o main.exe",
  sh="g++ -std=c++17 -Wall -g *.cpp -o main", tags="cpp gpp")
E("cpp_release", ["optimized c++ build", "compile c++ with optimization", "g++ -O2", "release build c++"],
  "Compile {{file}} with optimizations (-O2)",
  cmd="g++ -std=c++17 -O2 {{file}} -o {{file:stem}}.exe", ps="g++ -std=c++17 -O2 {{file}} -o {{file:stem}}.exe",
  sh="g++ -std=c++17 -O2 {{file}} -o {{file:stem}}", tags="cpp gpp")
E("cpp_clang", ["compile with clang", "clang++ compile", "clang build"],
  "Compile {{file}} with clang++",
  cmd="clang++ -std=c++17 -Wall {{file}} -o {{file:stem}}.exe", ps="clang++ -std=c++17 -Wall {{file}} -o {{file:stem}}.exe",
  sh="clang++ -std=c++17 -Wall {{file}} -o {{file:stem}}", tags="cpp llvm")
E("cpp_gdb", ["debug with gdb", "gdb", "debug c++ program", "debug the c program", "step through c++ code"],
  "Debug the compiled {{file:stem}} in gdb (built with -g)", cmd="gdb {{file:stem}}.exe", ps="gdb {{file:stem}}.exe",
  sh="gdb ./{{file:stem}}", tags="cpp c")

# ---- Rust
E("rust_run_file", ["run rust file", "rustc compile and run", "compile and run rust"],
  "Compile {{file}} with rustc, then run it", cmd="rustc {{file}} && .\\{{file:stem}}.exe",
  ps="rustc {{file}}; if ($?) { .\\{{file:stem}}.exe }", sh="rustc {{file}} && ./{{file:stem}}", tags="rs")
E("rust_compile", ["compile rust file", "rustc"], "Compile {{file}} with rustc", **ALL("rustc {{file}}"), tags="rs")
E("cargo_new", ["new rust project", "cargo new", "create rust project", "start a new rust app"],
  "Create a new Rust project named {{name}}", **ALL("cargo new {{name}}"), tags="rust",
  rx=[r"cargo new\s+(?P<name>[\w\-]+)", r"(?:called|named)\s+(?P<name>[\w\-]+)"])
E("cargo_run", ["cargo run", "run rust project", "run the rust app"], "Build and run the crate", **ALL("cargo run"), tags="rust")
E("cargo_build", ["cargo build", "build rust project", "compile rust code"], "Build the crate", **ALL("cargo build"), tags="rust")
E("cargo_release", ["cargo release build", "optimized rust build", "cargo build --release"],
  "Build an optimized release binary", **ALL("cargo build --release"), tags="rust")
E("cargo_test", ["cargo test", "run rust tests", "test the rust code"], "Run the Rust tests", **ALL("cargo test"), tags="rust")
E("cargo_add", ["cargo add", "add rust crate", "install rust dependency", "add a crate"],
  "Add the crate {{pkg}} to Cargo.toml", **ALL("cargo add {{pkg}}"), tags="rust",
  rx=[r"(?:cargo add|crate)\s+(?P<pkg>[\w\-]+)"])
E("cargo_fmt", ["format rust code", "cargo fmt", "rustfmt"], "Format the Rust code", **ALL("cargo fmt"), tags="rust")
E("cargo_clippy", ["lint rust code", "cargo clippy"], "Lint the Rust code with clippy", **ALL("cargo clippy"), tags="rust")

# ---- JavaScript / TypeScript extras
E("ts_run", ["run typescript file", "execute ts file", "tsx run", "run my typescript program"],
  "Run {{file}} with tsx (no build step)", **ALL("npx tsx {{file}}"), tags="typescript")
E("ts_build", ["compile typescript", "tsc", "build typescript project", "typescript compile"],
  "Compile the TypeScript project with tsc", **ALL("npx tsc"), tags="typescript")
E("ts_init", ["tsc --init", "create tsconfig", "set up typescript"], "Create a tsconfig.json", **ALL("npx tsc --init"), tags="typescript")
E("npm_init", ["npm init", "new node project", "create package.json", "start a node project"],
  "Create a package.json with defaults", **ALL("npm init -y"), tags="node javascript")
E("npm_test", ["npm test", "run javascript tests", "run node tests"], "Run the project's tests", **ALL("npm test"), tags="node")
E("npm_vite", ["new vite app", "create react app", "scaffold a frontend project", "npm create vite"],
  "Scaffold a new Vite app named {{name}}", **ALL("npm create vite@latest {{name}}"), tags="node javascript react")

# ---- C# / .NET
E("dotnet_new", ["new c# project", "dotnet new console", "create csharp app", "start a new .net project"],
  "Create a new C# console app named {{name}}", **ALL("dotnet new console -n {{name}}"), tags="csharp",
  rx=[r"-n\s+(?P<name>[\w.\-]+)", r"(?:called|named)\s+(?P<name>[\w.\-]+)"])
E("dotnet_run", ["dotnet run", "run c# program", "run the .net app", "run csharp project"],
  "Build and run the .NET project", **ALL("dotnet run"), tags="csharp")
E("dotnet_build", ["dotnet build", "build c# project", "compile csharp"], "Build the .NET project", **ALL("dotnet build"), tags="csharp")
E("dotnet_test", ["dotnet test", "run c# tests"], "Run the .NET tests", **ALL("dotnet test"), tags="csharp")
E("dotnet_add", ["add nuget package", "dotnet add package", "install c# package"],
  "Add the NuGet package {{pkg}}", **ALL("dotnet add package {{pkg}}"), tags="csharp",
  rx=[r"package\s+(?P<pkg>[A-Za-z][\w.\-]+)"])

# ---- Ruby / PHP
E("ruby_run", ["run ruby file", "execute ruby script", "run my ruby program"], "Run {{file}} with Ruby", **ALL("ruby {{file}}"))
E("ruby_bundle", ["bundle install", "install ruby gems", "install gemfile dependencies"],
  "Install the gems from the Gemfile", **ALL("bundle install"), tags="ruby")
E("php_run", ["run php file", "execute php script"], "Run {{file}} with PHP", **ALL("php {{file}}"))
E("php_server", ["php server", "php built in server", "serve php folder"],
  "Serve this folder with PHP's built-in server on port {{port}}", **ALL("php -S localhost:{{port}}"), d={"port": "8000"})
E("php_composer", ["composer install", "install php dependencies"], "Install the Composer dependencies",
  **ALL("composer install"), tags="php")

# ---- installing a toolchain
for _id, _lang, _win, _sh in (
        ("install_python", "python", "Python.Python.3.12", "python3 python3-pip python3-venv"),
        ("install_go", "go golang", "GoLang.Go", "golang-go"),
        ("install_java", "java jdk", "EclipseAdoptium.Temurin.21.JDK", "openjdk-21-jdk"),
        ("install_gcc", "c c++ gcc g++ compiler mingw", "BrechtSanders.WinLibs.POSIX.UCRT", "build-essential gdb"),
        ("install_node", "node nodejs javascript", "OpenJS.NodeJS.LTS", "nodejs npm"),
        ("install_rust", "rust cargo", "Rustlang.Rustup", "rustc cargo"),
        ("install_dotnet", "dotnet c# csharp .net", "Microsoft.DotNet.SDK.8", "dotnet-sdk-8.0"),
        ("install_git", "git", "Git.Git", "git"),
        ("install_docker", "docker", "Docker.DockerDesktop", "docker.io docker-compose-v2")):
    _w = _lang.split()
    E(_id, [f"install {w}" for w in _w] + [f"set up {_w[0]} on this pc", f"get the {_w[0]} compiler", f"download {_w[0]}"],
      f"Install {_w[0].capitalize() if _w[0] not in ('c', 'go') else {'c': 'GCC (C/C++)', 'go': 'Go'}[_w[0]]} with the system package manager",
      tags="install",
      cmd=f"winget install {_win}", ps=f"winget install {_win}", sh=f"sudo apt install -y {_sh}")

E("docker_ps", ["running containers", "docker ps", "list docker containers"],
  "List running Docker containers", cmd="docker ps", ps="docker ps", sh="docker ps")
E("docker_psa", ["all docker containers", "stopped containers"],
  "List all Docker containers, including stopped", cmd="docker ps -a", ps="docker ps -a", sh="docker ps -a")
E("docker_images", ["docker images", "list images"],
  "List local Docker images", cmd="docker images", ps="docker images", sh="docker images")
E("docker_run", ["run docker container", "start a container from image", "docker run interactive"],
  "Start an interactive container from image {{image}}",
  cmd="docker run -it --rm {{image}}", ps="docker run -it --rm {{image}}", sh="docker run -it --rm {{image}}")
E("docker_run_port", ["run nginx in docker on port 80", "run a container on a port", "start image and expose port",
                       "docker run with port mapping", "host an image on port"],
  "Run image {{image}} in the background, reachable on port {{port}}",
  cmd="docker run -d -p {{port}}:{{port}} {{image}}", ps="docker run -d -p {{port}}:{{port}} {{image}}",
  sh="docker run -d -p {{port}}:{{port}} {{image}}",
  rx=[r"\b(?:run|start|host|serve)\s+(?:an?\s+|the\s+)?(?P<image>[a-z][\w./:-]*)\s+(?:in\s+docker|container|image|on\s+port)",
      r"\bimage\s+(?P<image>[a-z][\w./:-]*)"])
E("k8s_pods", ["kubectl get pods", "list kubernetes pods", "show pods"], "List pods in the current namespace",
  cmd="kubectl get pods", ps="kubectl get pods", sh="kubectl get pods")
E("k8s_logs", ["pod logs", "kubectl logs", "follow kubernetes pod logs"], "Follow the logs of pod {{name}}",
  cmd="kubectl logs -f {{name}}", ps="kubectl logs -f {{name}}", sh="kubectl logs -f {{name}}")
E("k8s_apply", ["kubectl apply", "deploy yaml to kubernetes", "apply manifest"], "Apply the manifest {{file}}",
  cmd="kubectl apply -f {{file}}", ps="kubectl apply -f {{file}}", sh="kubectl apply -f {{file}}")
E("docker_build", ["build docker image", "docker build"],
  "Build a Docker image tagged {{name}} from the current folder",
  cmd="docker build -t {{name}} .", ps="docker build -t {{name}} .", sh="docker build -t {{name}} .")
E("docker_stopall", ["stop all containers", "kill all docker containers"],
  "Stop every running container",
  ps="docker ps -q | ForEach-Object { docker stop $_ }", sh="docker stop $(docker ps -q)", danger=True)
E("docker_logs", ["container logs", "docker logs", "follow container output"],
  "Follow the logs of container {{name}}",
  cmd="docker logs -f {{name}}", ps="docker logs -f {{name}}", sh="docker logs -f {{name}}")
E("docker_exec", ["shell into container", "docker exec bash", "open terminal in container"],
  "Open a shell inside container {{name}}",
  cmd="docker exec -it {{name}} sh", ps="docker exec -it {{name}} sh", sh="docker exec -it {{name}} sh")
E("compose_up", ["docker compose up", "start the stack", "bring up services"],
  "Start docker-compose services in the background",
  cmd="docker compose up -d", ps="docker compose up -d", sh="docker compose up -d")
E("compose_down", ["docker compose down", "stop the stack", "tear down services"],
  "Stop and remove docker-compose services",
  cmd="docker compose down", ps="docker compose down", sh="docker compose down")
E("docker_prune", ["clean up docker", "docker prune", "remove unused images and containers"],
  "Remove all unused Docker data (images, containers, networks)",
  cmd="docker system prune -a", ps="docker system prune -a", sh="docker system prune -a", danger=True)


# ---------------------------------------------------------------- browser, desktop
_SITE_NAMES = ("youtube|google|github|gmail|reddit|twitter|linkedin|stackoverflow|stack\\s+overflow|wikipedia|netflix|"
               "spotify|chatgpt|claude|whatsapp|facebook|instagram|amazon|maps|outlook|npm|pypi")
E("open_url", ["open website", "open youtube", "go to google.com", "open a link in the browser", "visit site",
               "open github in browser"],
  "Open {{site:url}} in your browser",
  cmd="start \"\" {{site:url}}", ps="Start-Process {{site:url}}", sh="explorer.exe {{site:url}}",
  rx=[r"\b(?:open|visit|go\s+to|launch|browse(?:\s+to)?|take\s+me\s+to)\s+(?:the\s+)?(?P<site>(?:https?://)?[\w-]+(?:\.[\w-]+)*"
      r"\.(?:com|org|net|io|dev|ai|edu|gov|co|app|me|tech|uk|pk|in|de)(?:/\S*)?)(?:\s|$)",
      r"\b(?:open|visit|go\s+to|launch|take\s+me\s+to)\s+(?:the\s+)?(?P<site>" + _SITE_NAMES + r")\b"])
E("web_search", ["search google for", "google something", "search the web for", "look it up online",
                 "search online for"],
  "Search the web for \"{{terms}}\"",
  cmd="start \"\" \"https://www.google.com/search?q={{terms:q}}\"",
  ps="Start-Process \"https://www.google.com/search?q={{terms:q}}\"",
  sh="explorer.exe \"https://www.google.com/search?q={{terms:q}}\"",
  rx=[r"(?:^|\bto\s+)(?:google|search\s+(?:on\s+)?(?:google|the\s+web|the\s+internet|online|web)(?:\s+for)?|"
      r"look\s+up)\s+(?P<terms>.+?)(?:\s+(?:on|in)\s+(?:google|the\s+web|the\s+internet)|\s+online)?$"])
E("yt_search", ["search youtube for", "find a video on youtube", "youtube search"],
  "Search YouTube for \"{{terms}}\"",
  cmd="start \"\" \"https://www.youtube.com/results?search_query={{terms:q}}\"",
  ps="Start-Process \"https://www.youtube.com/results?search_query={{terms:q}}\"",
  sh="explorer.exe \"https://www.youtube.com/results?search_query={{terms:q}}\"",
  rx=[r"\b(?:search\s+(?:on\s+)?youtube\s+(?:for\s+)?|youtube\s+search\s+(?:for\s+)?|play\s+)(?P<terms>.+?)(?:\s+on\s+youtube)?$",
      r"\b(?:find|search\s+for|look\s+up)\s+(?P<terms>.+?)\s+on\s+youtube$"])
E("usb", ["list usb devices", "show connected usb", "what is plugged in"], "List connected USB devices",
  ps="Get-PnpDevice -Class USB -PresentOnly | Select-Object FriendlyName, Status",
  cmd="pnputil /enum-devices /connected /class USB", sh="lsusb")
E("mac_addr", ["what is my mac address", "show mac address", "network card hardware address"],
  "Show the MAC address of each network adapter",
  cmd="getmac /v", ps="Get-NetAdapter | Select-Object Name, MacAddress, Status", sh="ip link")
E("speedtest", ["speed test", "test my internet speed", "how fast is my internet"],
  "Open a speed test (fast.com) in your browser",
  cmd="start \"\" https://fast.com", ps="Start-Process https://fast.com", sh="explorer.exe https://fast.com")
E("disk_cleanup", ["clean up disk", "free up disk space", "run disk cleanup"], "Open Disk Cleanup",
  cmd="cleanmgr", ps="cleanmgr", sh="sudo apt autoremove -y && sudo apt clean")
E("media_convert", ["convert video to gif", "convert mp4 to mp3", "extract audio from video", "change video format",
                     "convert audio file"],
  "Convert {{file}} to {{file:stem}}.{{ext}} with ffmpeg",
  **{f: "ffmpeg -i {{file}} {{file:stem}}.{{ext}}" for f in ("cmd", "ps", "sh")},
  rx=[r"\b(?:to|into|as)\s+(?:an?\s+)?\.?(?P<ext>mp3|mp4|gif|wav|webm|mkv|avi|mov|m4a|ogg|flac|aac)\b"])
E("csv_to_json", ["convert csv to json", "csv to json", "turn a spreadsheet csv into json"],
  "Convert {{file}} to {{file:stem}}.json",
  ps="Import-Csv {{file}} | ConvertTo-Json | Set-Content {{file:stem}}.json",
  cmd="powershell -NoProfile -c \"Import-Csv {{file}} | ConvertTo-Json | Set-Content {{file:stem}}.json\"",
  sh="python3 -c 'import csv,json,sys; json.dump(list(csv.DictReader(open(sys.argv[1]))), sys.stdout, indent=2)' {{file}} > {{file:stem}}.json")
E("image_convert", ["convert png to jpg", "convert image format", "change picture to webp", "turn a photo into a jpg"],
  "Convert {{file}} to {{file:stem}}.{{ext}} with ImageMagick",
  **{f: "magick {{file}} {{file:stem}}.{{ext}}" for f in ("cmd", "ps", "sh")},
  rx=[r"\b(?:to|into|as)\s+(?:an?\s+)?\.?(?P<ext>png|jpe?g|webp|gif|bmp|ico|tiff?|avif|heic)\b"])
E("doc_convert", ["convert docx to markdown", "convert markdown to pdf", "turn a word document into html", "convert document format"],
  "Convert {{file}} to {{file:stem}}.{{ext}} with pandoc",
  **{f: "pandoc {{file}} -o {{file:stem}}.{{ext}}" for f in ("cmd", "ps", "sh")},
  rx=[r"\b(?:to|into|as)\s+(?:an?\s+)?\.?(?P<ext>md|markdown|docx|html|pdf|epub|odt|rst|latex|tex|pptx)\b"])
E("video_trim", ["trim video from 10 to 20 seconds", "cut a piece out of a video", "clip part of an mp4 or mp3"],
  "Cut {{file}} from {{from}} to {{to}} (seconds, or like 00:01:30) with ffmpeg",
  **{f: "ffmpeg -ss {{from}} -to {{to}} -i {{file}} -c copy {{file:stem}}-cut{{file:ext}}" for f in ("cmd", "ps", "sh")},
  rx=[r"\b(?:from\s+)?(?P<from>\d[\d:.]*)\s*(?:s|sec|seconds?)?\s*(?:to|until|till|-)\s*(?P<to>\d[\d:.]*)"])
E("py_isort", ["sort python imports", "organize imports in python", "isort"],
  "Sort the imports in the Python code with isort",
  cmd="python -m isort .", ps="python -m isort .", sh="python3 -m isort .", tags="python")
E("calc", ["open calculator", "calculator", "calc"], "Open the calculator",
  cmd="calc", ps="Start-Process calc", sh="calc.exe")
E("screenshot", ["take a screenshot", "screen capture", "snip the screen", "screenshot"],
  "Take a screenshot (pick an area)",
  cmd="start ms-screenclip:", ps="Start-Process ms-screenclip:", sh="explorer.exe ms-screenclip:")
E("wifi_off", ["turn off wifi", "disable wifi", "wifi off"], "Turn Wi-Fi off (needs admin on Windows)",
  cmd="netsh interface set interface name=\"Wi-Fi\" admin=disabled",
  ps="netsh interface set interface name=\"Wi-Fi\" admin=disabled",
  sh="netsh.exe interface set interface name=\"Wi-Fi\" admin=disabled")
E("wifi_on", ["turn on wifi", "enable wifi", "wifi on"], "Turn Wi-Fi on (needs admin on Windows)",
  cmd="netsh interface set interface name=\"Wi-Fi\" admin=enabled",
  ps="netsh interface set interface name=\"Wi-Fi\" admin=enabled",
  sh="netsh.exe interface set interface name=\"Wi-Fi\" admin=enabled")

_VOL = "$w = New-Object -ComObject WScript.Shell; 1..5 | ForEach-Object { $w.SendKeys([char]%d) }"
E("volume_up", ["volume up", "turn the volume up", "louder", "increase volume"], "Turn the volume up",
  ps=_VOL % 175, cmd='powershell -c "' + (_VOL % 175).replace('"', "'") + '"',
  sh="powershell.exe -c '" + _VOL % 175 + "'")
E("volume_down", ["volume down", "turn the volume down", "quieter", "decrease volume"], "Turn the volume down",
  ps=_VOL % 174, cmd='powershell -c "' + (_VOL % 174).replace('"', "'") + '"',
  sh="powershell.exe -c '" + _VOL % 174 + "'")
E("mute", ["mute", "mute the sound", "unmute", "toggle mute"], "Mute / unmute the sound",
  ps="(New-Object -ComObject WScript.Shell).SendKeys([char]173)",
  cmd="powershell -c \"(New-Object -ComObject WScript.Shell).SendKeys([char]173)\"",
  sh="powershell.exe -c '(New-Object -ComObject WScript.Shell).SendKeys([char]173)'")

# ---------------------------------------------------------------- hello world starters
E('hello_c', ['hello world in c', 'write a c hello world program', 'starter c file'],
  "Write a hello-world c program to hello.c",
  ps='Set-Content hello.c \'#include <stdio.h>\', \'\', \'int main(void) {\', \'    printf("hello world\\n");\', \'    return 0;\', \'}\'',
  sh='printf \'%s\\n\' \'#include <stdio.h>\' \'\' \'int main(void) {\' \'    printf("hello world\\n");\' \'    return 0;\' \'}\' > hello.c')
E('hello_cpp', ['hello world in c++', 'hello world in cpp', 'write a c++ hello world program', 'starter c++ file'],
  "Write a hello-world c++ program to hello.cpp",
  ps='Set-Content hello.cpp \'#include <iostream>\', \'\', \'int main() {\', \'    std::cout << "hello world" << std::endl;\', \'}\'',
  sh='printf \'%s\\n\' \'#include <iostream>\' \'\' \'int main() {\' \'    std::cout << "hello world" << std::endl;\' \'}\' > hello.cpp')
E('hello_python', ['hello world in python', 'hello world in py', 'write a python hello world program', 'starter python file'],
  "Write a hello-world python program to hello.py",
  ps='Set-Content hello.py \'print("hello world")\'',
  sh='printf \'%s\\n\' \'print("hello world")\' > hello.py')
E('hello_go', ['hello world in go', 'hello world in golang', 'write a go hello world program', 'starter go file'],
  "Write a hello-world go program to main.go",
  ps='Set-Content main.go \'package main\', \'\', \'import "fmt"\', \'\', \'func main() {\', \'    fmt.Println("hello world")\', \'}\'',
  sh='printf \'%s\\n\' \'package main\' \'\' \'import "fmt"\' \'\' \'func main() {\' \'    fmt.Println("hello world")\' \'}\' > main.go')
E('hello_java', ['hello world in java', 'write a java hello world program', 'starter java file'],
  "Write a hello-world java program to Main.java",
  ps='Set-Content Main.java \'public class Main {\', \'    public static void main(String[] args) {\', \'        System.out.println("hello world");\', \'    }\', \'}\'',
  sh='printf \'%s\\n\' \'public class Main {\' \'    public static void main(String[] args) {\' \'        System.out.println("hello world");\' \'    }\' \'}\' > Main.java')
E('hello_rust', ['hello world in rust', 'write a rust hello world program', 'starter rust file'],
  "Write a hello-world rust program to main.rs",
  ps='Set-Content main.rs \'fn main() {\', \'    println!("hello world");\', \'}\'',
  sh='printf \'%s\\n\' \'fn main() {\' \'    println!("hello world");\' \'}\' > main.rs')
E('hello_js', ['hello world in javascript', 'hello world in js', 'hello world in node', 'write a javascript hello world program', 'starter javascript file'],
  "Write a hello-world javascript program to hello.js",
  ps='Set-Content hello.js \'console.log("hello world");\'',
  sh='printf \'%s\\n\' \'console.log("hello world");\' > hello.js')

# ---------------------------------------------------------------- the other languages, toolchains and frameworks
from .stacks import add_recipes  # noqa: E402

add_recipes(E)
_BY_ID = {e.id: e for e in ENTRIES}
assert len(_BY_ID) == len(ENTRIES), "two recipes share an id"


def by_id(eid: str) -> Entry | None:
    return _BY_ID.get(eid)
