#!/usr/bin/env bash
# v1.0.0: install the per-user checker and optional Artemis browser launchers.
set -euo pipefail
SCRIPT_VERSION=1.0.0
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
logo_source="$source_dir/../../website/theatre/media/catnap-mark.png"
if [[ -f "$source_dir/catnap-mark.png" ]]; then logo_source="$source_dir/catnap-mark.png"; fi
artemis=0
key_file=
while [[ $# -gt 0 ]]; do
    case "$1" in
        --artemis) artemis=1; shift ;;
        --key-file) key_file=$2; shift 2 ;;
        *) printf 'Usage: %s [--artemis] [--key-file FILE] (v%s)\n' "$0" "$SCRIPT_VERSION" >&2; exit 2 ;;
    esac
done

data_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}
state_dir=${XDG_STATE_HOME:-"$HOME/.local/state"}/catnap-stream-check
app_dir="$data_dir/catnap-stream-check"
apps="$data_dir/applications"
umask 077
install -d -m 0700 "$app_dir" "$state_dir"
mkdir -p -- "$apps"
for file in helper.py diagnostics.py index.html app.css app.js launch.sh; do
    install -m 0600 "$source_dir/$file" "$app_dir/$file"
done
install -m 0600 "$logo_source" "$app_dir/catnap-mark.png"
if [[ -n "$key_file" ]]; then
    if ! grep -qxE '[a-f0-9]{64}' "$key_file"; then
        printf 'Upload key file has an invalid format.\n' >&2
        exit 1
    fi
    install -m 0600 "$key_file" "$state_dir/upload-key"
fi

python3 - "$app_dir" "$apps" "$artemis" <<'PY'
from pathlib import Path
import sys

app = Path(sys.argv[1])
menus = Path(sys.argv[2])
artemis = sys.argv[3] == "1"

def field(value):
    return str(value).replace("\\", "\\\\")

def quote_exec(value):
    return '"' + field(str(value).replace("%", "%%").replace("\\", "\\\\")
                        .replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")) + '"'

def launcher(name, file, command, extra=""):
    (menus / file).write_text(
        f"[Desktop Entry]\nType=Application\nVersion=1.0\nName={name}\nExec={command}\n"
        f"Icon={field(app / 'catnap-mark.png')}\nTerminal=false\nCategories=AudioVideo;\n{extra}"
    )

entry = "catnap-stream-check.desktop"
launch = "/bin/bash " + quote_exec(app / "launch.sh")
launcher("Catnap Stream Check", entry, launch + " %u", "MimeType=x-scheme-handler/catnap-stream-check;\n")
if artemis:
    launcher("Catnap Brave (Audio Logs)", "catnap-brave-audio.desktop", launch + " browser")
PY
if [[ "$artemis" -eq 1 ]]; then
    touch "$state_dir/open-profile-ina"
fi
if command -v update-desktop-database >/dev/null; then update-desktop-database "$apps"; fi
if command -v xdg-mime >/dev/null; then
    mkdir -p -- "${XDG_CONFIG_HOME:-"$HOME/.config"}"
    # Use the freedesktop association writer on KDE 6, where qtpaths is named qtpaths6.
    XDG_CURRENT_DESKTOP=X-Generic KDE_SESSION_VERSION=0 xdg-mime default \
        catnap-stream-check.desktop x-scheme-handler/catnap-stream-check
fi
printf 'Catnap Stream Check %s installed. Open it from the app menu.\n' "$SCRIPT_VERSION"
