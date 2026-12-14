"""Package vscode-jinni/ into a .vsix (no npm/vsce needed) and optionally install it.

    python tools/build_vsix.py                  # shareable build: dist/jinni-terminal-<ver>.vsix
    python tools/build_vsix.py --dev --install  # your machine: runs the engine straight from this checkout

Shareable builds carry the engine as a wheel (extension/engine/*.whl) that the extension installs into a private
virtual environment on first use. They contain no local paths. --dev builds instead record this folder and this
Python in engine.json (and are named *-dev.vsix so they don't get shared by accident).
"""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "vscode-jinni")
DIST = os.path.join(ROOT, "dist")

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".png" ContentType="image/png"/>
  <Default Extension=".txt" ContentType="text/plain"/>
  <Default Extension=".whl" ContentType="application/zip"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""


def manifest(pkg):
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"
                 xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{pkg['name']}" Version="{pkg['version']}" Publisher="{pkg['publisher']}"/>
    <DisplayName>{escape(pkg['displayName'])}</DisplayName>
    <Description xml:space="preserve">{escape(pkg['description'])}</Description>
    <Tags>{escape(','.join(pkg.get('keywords', [])))}</Tags>
    <Categories>{escape(','.join(pkg.get('categories', [])))}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{pkg['engines']['vscode']}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
      <Property Id="Microsoft.VisualStudio.Services.Links.Source" Value="https://github.com/KHAYAM-HEHE/Jinni.git"/>
      <Property Id="Microsoft.VisualStudio.Services.Branding.Color" Value="#1b1530"/>
      <Property Id="Microsoft.VisualStudio.Services.Branding.Theme" Value="dark"/>
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Changelog" Path="extension/CHANGELOG.md" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/icon.png" Addressable="true"/>
  </Assets>
</PackageManifest>
"""


def build_wheel() -> str:
    out = os.path.join(ROOT, "build", "wheel")
    shutil.rmtree(os.path.join(ROOT, "build", "lib"), ignore_errors=True)  # stale copies (old indexes) end up in the wheel
    shutil.rmtree(out, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "pip", "wheel", ROOT, "--no-deps", "--no-build-isolation", "-q", "-w", out],
                   check=True)
    whl = [f for f in os.listdir(out) if f.endswith(".whl")]
    if not whl:
        raise SystemExit("wheel build failed")
    return os.path.join(out, whl[0])


def build(dev: bool = False) -> str:
    with open(os.path.join(EXT, "package.json"), encoding="utf-8") as f:
        pkg = json.load(f)
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, f"{pkg['name']}-{pkg['version']}{'-dev' if dev else ''}.vsix")
    wheel = None if dev else build_wheel()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("extension.vsixmanifest", manifest(pkg))
        for name in ("package.json", "extension.js", "README.md", "CHANGELOG.md", "icon.png"):
            z.write(os.path.join(EXT, name), f"extension/{name}")
        z.write(os.path.join(ROOT, "LICENSE"), "extension/LICENSE.txt")
        if dev:
            z.writestr("extension/engine.json", json.dumps({"root": ROOT, "python": sys.executable}, indent=2))
        else:
            z.write(wheel, f"extension/engine/{os.path.basename(wheel)}")
    return out


def main():
    out = build(dev="--dev" in sys.argv)
    print("built", out)
    if "--install" in sys.argv:
        code = shutil.which("code") or shutil.which("code.cmd")
        if not code:
            print("VS Code's `code` command was not found; install the .vsix from the Extensions view (… → Install from VSIX)")
            return 1
        for old in ("jinni-local.jinni-terminal", "khadim-local.khadim-terminal", "khayam-hehe.jinni-terminal"):  # earlier publisher ids
            subprocess.run([code, "--uninstall-extension", old], capture_output=True, text=True)
        r = subprocess.run([code, "--install-extension", out, "--force"], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        return r.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
