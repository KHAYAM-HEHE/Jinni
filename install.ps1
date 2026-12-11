<#
  Khadim installer (per-user, no admin).

    powershell -ExecutionPolicy Bypass -File install.ps1             # install / repair
    powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall  # remove the profile + VS Code extension

  What it does:
    1. pip install --user -e .   -> `python -m khadim` works from any folder, and khadim.exe is created
    2. puts Python's user Scripts folder on your user PATH -> type `khadim` in any terminal
    3. adds a "Khadim" profile to Windows Terminal (a fragment file; your settings.json is not touched)
    4. builds and installs the VS Code extension -> "Khadim" in the terminal + menu
  Your learned memory and your own commands live in %USERPROFILE%\.khadim and are never touched.
#>
param([switch]$Uninstall, [string]$Python = "python")

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$fragDir = Join-Path $env:LOCALAPPDATA "Microsoft\Windows Terminal\Fragments\Khadim"
$fragFile = Join-Path $fragDir "khadim.json"
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Step($msg) { Write-Host "-> $msg" -ForegroundColor Cyan }

if ($Uninstall) {
    Step "removing the Windows Terminal profile"
    if (Test-Path $fragDir) { Remove-Item -Recurse -Force $fragDir }
    Step "removing the VS Code extension"
    if (Get-Command code -ErrorAction SilentlyContinue) { & code --uninstall-extension khadim-local.khadim-terminal }
    Step "uninstalling the python package"
    & $Python -m pip uninstall -y khadim
    Write-Host "done. (%USERPROFILE%\.khadim with your memory and commands was left in place.)"
    exit 0
}

$py = (& $Python -c "import sys; print(sys.executable)").Trim()
if (-not $py) { throw "python not found; pass -Python C:\path\to\python.exe" }
Write-Host "using $py"

Step "installing khadim (editable, so edits in $root take effect immediately)"
& $py -m pip install --user --quiet --disable-pip-version-check --no-warn-script-location -e $root
if ($LASTEXITCODE) { throw "pip install failed" }

Step "putting the khadim command on your PATH"
$scripts = (& $py -c "import sysconfig, os; print(sysconfig.get_path('scripts', f'{os.name}_user'))").Trim()
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$parts = @($userPath -split ";" | Where-Object { $_ })
if ($parts -notcontains $scripts) {
    [Environment]::SetEnvironmentVariable("Path", (($parts + $scripts) -join ";"), "User")
    Write-Host "   added $scripts (new terminals will see it)"
} else {
    Write-Host "   already there"
}

Step "adding the Khadim profile to Windows Terminal"
New-Item -ItemType Directory -Force $fragDir | Out-Null
$wtProfile = [ordered]@{
    profiles = @([ordered]@{
        guid              = "{8d3c4f2a-6b1e-4f3a-9c7d-2e5b1a0f4c61}"
        name              = "Khadim"
        commandline       = "`"$py`" -m khadim"
        startingDirectory = "%USERPROFILE%"
        icon              = [string][char]0x2728
        tabTitle          = "Khadim"
        suppressApplicationTitle = $true
    })
}
[IO.File]::WriteAllText($fragFile, ($wtProfile | ConvertTo-Json -Depth 5), $utf8)
Write-Host "   $fragFile"

Step "installing the VS Code extension"
if (Get-Command code -ErrorAction SilentlyContinue) {
    & $py (Join-Path $root "tools\build_vsix.py") --install
} else {
    & $py (Join-Path $root "tools\build_vsix.py")
    Write-Host "   VS Code's 'code' command not found: install dist\*.vsix via Extensions > ... > Install from VSIX"
}

Write-Host ""
Write-Host "Khadim is installed:" -ForegroundColor Green
Write-Host "  * any terminal:      khadim            (open a NEW terminal first so PATH refreshes)"
Write-Host "  * Windows Terminal:  new tab dropdown > Khadim"
Write-Host "  * VS Code:           terminal + dropdown > Khadim, or Ctrl+Alt+K"
Write-Host "                       'Khadim: Make Khadim the Default Terminal' from the command palette"

