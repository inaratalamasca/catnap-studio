# Artemis Stream Check 1.0.1

Open **Catnap Stream Check** from the app menu and keep the browser tab open. Pick **I hear it** or **They hear it** under hosting, or **I hear it** under listening. **Send report** sends the Linux diagnostic bundle to the private Catnap inbox. **Save a copy** downloads the ZIP. The show field suggests the current AIU calendar entry and accepts a substitute name.

## Installation

On a PipeWire Linux desktop with Python 3, Bash and XDG desktop integration:

```bash
bash tools/stream-check-linux/install.sh --artemis --key-file /path/to/private-upload-key
```

The optional Artemis setting opens the Ina Brave profile and adds **Catnap Brave (Audio Logs)**. Use that launcher the next time you start Brave from fully closed. The helper also reads existing Brave logs when present. It does not restart the browser. Other Linux users can omit the Artemis setting to use their default browser.

The helper binds only to 127.0.0.1 and opens the controls in the browser. It uses a fresh local session token and expects requests from its own page. It stops after 15 minutes without a connected page. Full upload authorization uses a separate private key in the per-user state directory. The key travels over HTTPS to the existing report endpoint and stays out of the page and archive.

A mark captures PipeWire devices, ports, nodes, links, channel volumes, formats and counters, PulseAudio state, ALSA state, CPU and memory, internet and router pings, audio-related services and journal events, and bounded tails of available Brave, OBS and Discord logs. It samples the active graph again shortly after the click. The helper reads the running audio setup without changing routing or recording audio. Logs and graph data can contain machine and application details. Review the local copy before sharing it elsewhere.

The **Send report** and **Save a copy** controls become available after capture. Each batch supports eight marks. Local copies remain in `$XDG_STATE_HOME/catnap-stream-check/captures` or `~/.local/state/catnap-stream-check/captures`.
