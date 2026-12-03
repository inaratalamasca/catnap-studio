#!/usr/bin/env bash
# v1.0.0: open the Linux checker or start Brave with targeted audio logging.
set -euo pipefail
SCRIPT_VERSION=1.0.0
app_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
state_dir=${XDG_STATE_HOME:-"$HOME/.local/state"}/catnap-stream-check
umask 077
mkdir -p -- "$state_dir"
if [[ ${1:-} == browser ]]; then
    if ! command -v brave-browser >/dev/null; then
        printf 'Brave is unavailable (v%s).\n' "$SCRIPT_VERSION" >&2
        exit 1
    fi
    export CHROME_LOG_FILE="$state_dir/brave-debug.log"
    exec brave-browser '--profile-directory=Profile Ina' --enable-logging \
        '--vmodule=*pipewire*=1,*audio_service*=1,*audio_manager*=1,*webrtc_audio*=1,*media_stream*=1'
fi
exec python3 -B "$app_dir/helper.py"
