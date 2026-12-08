#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="${HOME}/.local/share/xed/plugins"

mkdir -p "${PLUGIN_DIR}"

ln -sfn "${REPO_DIR}/markdown_preview.plugin" "${PLUGIN_DIR}/markdown_preview.plugin"
ln -sfn "${REPO_DIR}/markdown_preview" "${PLUGIN_DIR}/markdown_preview"

echo "Installed Markdown Preview plugin symlinks into ${PLUGIN_DIR}"
echo "Restart Xed and enable 'Markdown Preview' in Edit -> Preferences -> Plugins."
