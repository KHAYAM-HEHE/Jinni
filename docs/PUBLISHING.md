# Publishing Jinni

There are three channels, from easiest to widest reach.

## 1. GitHub Release (friends download a file)

1. Push your work to `main`.
2. Tag a version: `git tag v0.2.0 && git push origin v0.2.0`.
3. The `release` workflow builds `jinni_shell-0.2.0-py3-none-any.whl`, the sdist and `jinni-terminal-0.2.0.vsix`, and attaches them to the release.

Friends then run `code --install-extension jinni-terminal-0.2.0.vsix`, or `pip install` the wheel.

To build the same files locally:

```
pip install build
python -m build                 # dist/*.whl, dist/*.tar.gz
python tools/build_vsix.py      # dist/jinni-terminal-<ver>.vsix  (shareable; no local paths inside)
```

Never share a `*-dev.vsix`. It is the build `install.ps1` makes for your own machine, and it records your local paths.

## 2. PyPI (`pip install jinni-shell`)

The name `jinni` is taken on PyPI, so the distribution is called **`jinni-shell`**. The command and the import name are still `jinni`.

1. Create an account at <https://pypi.org> and an API token.
2. Upload:
   ```
   pip install twine
   twine upload dist/jinni_shell-*.whl dist/jinni_shell-*.tar.gz
   ```

## 3. VS Code Marketplace / Open VSX (searchable inside VS Code)

1. Create the publisher **`khadimsoft`** (display name "Khadim Soft") at <https://marketplace.visualstudio.com/manage>. It must match `"publisher"` in `vscode-jinni/package.json`.
2. Create an Azure DevOps personal access token with the **Marketplace (Manage)** scope.
3. Upload `dist/jinni-terminal-<ver>.vsix` from the publisher page (**New extension → Visual Studio Code**), or use the CLI:
   ```
   npx @vscode/vsce publish --packagePath dist/jinni-terminal-0.2.0.vsix
   ```
4. Optional: publish the same file to Open VSX (used by VSCodium and Cursor):
   ```
   npx ovsx publish dist/jinni-terminal-0.2.0.vsix -p <token>
   ```

## Refreshing the demo GIF

```
pip install pywinpty pyte pillow
python tools/make_demo_gif.py    # docs/demo.gif, recorded from the real shell
```
