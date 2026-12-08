#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="${HOME}/.local/share/xed/plugins"

mkdir -p "${PLUGIN_DIR}"

ln -sfn "${REPO_DIR}/markdown_preview.plugin" "${PLUGIN_DIR}/markdown_preview.plugin"
ln -sfn "${REPO_DIR}/markdown_preview" "${PLUGIN_DIR}/markdown_preview"

if command -v gsettings >/dev/null 2>&1; then
    python3 - <<'PY'
import ast
import subprocess

schema = "org.x.editor.plugins"
key = "active-plugins"
cur = subprocess.check_output(["gsettings", "get", schema, key], text=True).strip()
plugins = ast.literal_eval(cur)
if "markdown_preview" not in plugins:
    plugins.append("markdown_preview")
    subprocess.check_call(["gsettings", "set", schema, key, repr(plugins)])
    print("Enabled 'markdown_preview' in Xed active-plugins.")
else:
    print("'markdown_preview' is already enabled in Xed active-plugins.")
PY
fi

echo "Installed Markdown Preview plugin symlinks into ${PLUGIN_DIR}"
echo "Restart Xed to use the toolbar toggle button."
