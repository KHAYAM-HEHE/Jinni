"""Package vscode-khadim/ into a .vsix (no npm/vsce needed) and optionally install it.

    python tools/build_vsix.py            # build dist/khadim-terminal-<ver>.vsix
    python tools/build_vsix.py --install  # build and install into VS Code (`code --install-extension`)

The package records where this Khadim folder is and which Python built it (engine.json), so the extension
can launch the engine without any setup.
"""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "vscode-khadim")
DIST = os.path.join(ROOT, "dist")

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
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
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
  </Assets>
</PackageManifest>
"""


def build() -> str:
    with open(os.path.join(EXT, "package.json"), encoding="utf-8") as f:
        pkg = json.load(f)
    engine = {"root": ROOT, "python": sys.executable}
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, f"{pkg['name']}-{pkg['version']}.vsix")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("extension.vsixmanifest", manifest(pkg))
        for name in ("package.json", "extension.js", "README.md"):
            z.write(os.path.join(EXT, name), f"extension/{name}")
        z.writestr("extension/engine.json", json.dumps(engine, indent=2))
    return out


def main():
    out = build()
    print("built", out)
    if "--install" in sys.argv:
        code = shutil.which("code") or shutil.which("code.cmd")
        if not code:
            print("VS Code's `code` command was not found; install the .vsix from the Extensions view (… → Install from VSIX)")
            return 1
        r = subprocess.run([code, "--install-extension", out, "--force"], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        return r.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
