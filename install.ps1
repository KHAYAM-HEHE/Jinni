<#
  Jinni installer (per-user, no admin).

    powershell -ExecutionPolicy Bypass -File install.ps1             # install / repair
    powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall  # remove the profile + VS Code extension

  What it does:
    1. pip install --user -e .   -> `python -m jinni` works from any folder, and jinni.exe is created
    2. puts Python's user Scripts folder on your user PATH -> type `jinni` in any terminal
    3. adds a "Jinni" profile to Windows Terminal (a fragment file; your settings.json is not touched)
    4. builds and installs the VS Code extension -> "Jinni" in the terminal + menu
  Your learned memory and your own commands live in %USERPROFILE%\.jinni and are never touched.
#>
param([switch]$Uninstall, [string]$Python = "python")

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$fragDir = Join-Path $env:LOCALAPPDATA "Microsoft\Windows Terminal\Fragments\Jinni"
$fragFile = Join-Path $fragDir "jinni.json"
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Step($msg) { Write-Host "-> $msg" -ForegroundColor Cyan }

if ($Uninstall) {
    Step "removing the Windows Terminal profile"
    if (Test-Path $fragDir) { Remove-Item -Recurse -Force $fragDir }
    Step "removing the VS Code extension"
    if (Get-Command code -ErrorAction SilentlyContinue) { & code --uninstall-extension khadimsoft.jinni-terminal }
    Step "uninstalling the python package"
    & $Python -m pip uninstall -y jinni
    Write-Host "done. (%USERPROFILE%\.jinni with your memory and commands was left in place.)"
    exit 0
}

$py = (& $Python -c "import sys; print(sys.executable)").Trim()
if (-not $py) { throw "python not found; pass -Python C:\path\to\python.exe" }
Write-Host "using $py"

Step "installing jinni (editable, so edits in $root take effect immediately)"
& $py -m pip install --user --quiet --disable-pip-version-check --no-warn-script-location -e $root
if ($LASTEXITCODE) { throw "pip install failed" }

Step "putting the jinni command on your PATH"
$scripts = (& $py -c "import sysconfig, os; print(sysconfig.get_path('scripts', f'{os.name}_user'))").Trim()
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$parts = @($userPath -split ";" | Where-Object { $_ })
if ($parts -notcontains $scripts) {
    [Environment]::SetEnvironmentVariable("Path", (($parts + $scripts) -join ";"), "User")
    Write-Host "   added $scripts (new terminals will see it)"
} else {
    Write-Host "   already there"
}

Step "adding the Jinni profile to Windows Terminal"
New-Item -ItemType Directory -Force $fragDir | Out-Null
$wtProfile = [ordered]@{
    profiles = @([ordered]@{
        guid              = "{8d3c4f2a-6b1e-4f3a-9c7d-2e5b1a0f4c61}"
        name              = "Jinni"
        commandline       = "`"$py`" -m jinni"
        startingDirectory = "%USERPROFILE%"
        icon              = [string][char]0x2728
        tabTitle          = "Jinni"
        suppressApplicationTitle = $true
    })
}
[IO.File]::WriteAllText($fragFile, ($wtProfile | ConvertTo-Json -Depth 5), $utf8)
Write-Host "   $fragFile"

Step "installing the VS Code extension"
if (Get-Command code -ErrorAction SilentlyContinue) {
    & $py (Join-Path $root "tools\build_vsix.py") --dev --install
} else {
    & $py (Join-Path $root "tools\build_vsix.py") --dev
    Write-Host "   VS Code's 'code' command not found: install dist\*.vsix via Extensions > ... > Install from VSIX"
}

Write-Host ""
Write-Host "Jinni is installed:" -ForegroundColor Green
Write-Host "  * any terminal:      jinni            (open a NEW terminal first so PATH refreshes)"
Write-Host "  * Windows Terminal:  new tab dropdown > Jinni"
Write-Host "  * VS Code:           terminal + dropdown > Jinni, or Ctrl+Alt+K"
Write-Host "                       'Jinni: Make Jinni the Default Terminal' from the command palette"


