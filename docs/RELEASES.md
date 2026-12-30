# Catnap Theatre development downloads

Updated December 30, 2026. Choose a packaged extension ZIP for Chrome or Brave on desktop. Install between shows.

| Edition | Package | Verify | Setup |
| --- | --- | --- | --- |
| [Community 0.11.5](https://github.com/inaratalamasca/catnap-theatre/releases/tag/v0.11.5-community-preview) · public | [Community ZIP](https://github.com/inaratalamasca/catnap-theatre/releases/download/v0.11.5-community-preview/Catnap-Theatre-Community-v0.11.5.zip) | [SHA-256](https://github.com/inaratalamasca/catnap-theatre/releases/download/v0.11.5-community-preview/Catnap-Theatre-Community-v0.11.5.zip.sha256) | [Community guide](https://github.com/inaratalamasca/catnap-theatre/tree/v0.11.5-community-preview/releases/community-0.11.5) |
| [Host 0.13.6](https://github.com/inaratalamasca/catnap-radio-hosting/releases/tag/v0.13.6-host-preview) · private | [Host ZIP](https://github.com/inaratalamasca/catnap-radio-hosting/releases/download/v0.13.6-host-preview/Catnap-Advanced-Theatre-Inbox-Dev-v0.13.6.zip) | [SHA-256](https://github.com/inaratalamasca/catnap-radio-hosting/releases/download/v0.13.6-host-preview/SHA256SUMS.txt) | [Host guide](https://github.com/inaratalamasca/catnap-radio-hosting/tree/v0.13.6-host-preview/releases/host-0.13.6/extension) |

Download the checksum file beside the ZIP. Run `sha256sum -c CHECKSUM_FILE` on Linux or `shasum -a 256 -c CHECKSUM_FILE` on macOS with the downloaded checksum filename. On Windows use `Get-FileHash .\filename.zip -Algorithm SHA256` and compare the result. Extract the ZIP and use **Developer mode → Load unpacked** on the folder containing `manifest.json`.

## Shared features

Both editions can replay an archived Catnap playlist with title, host credits, available artwork and mixed-source tracks. Replays start paused and stay local. New shows can publish a public running order. Both editions support six visual positions and a separate full-stage overlay. Discord announcements are optional and require selecting a signed-in text tab. The extension requests the debugger permission for keyboard submission.

### [Supported queue sources](https://catnapradio.com/theatre/#sources)

Use **Running order → Add next** in Host or **Add songs** in Community. The AIU Inbox handles Suno and YouTube. Both queues accept Suno, YouTube, Rumble watch and embed links, SoundCloud, Spotify, Google Flow Music, Mureka, Treblo, Sonauto and Mozart. Sonauto links resolve as Treblo. Playback depends on provider permissions and media availability.

Direct HTTPS links can point to MP4 video or MP3, WAV, FLAC, M4A, OGG, Opus and AAC audio. WebM works as a muted Media Board visual.

## Community 0.11.5

Start in **Show controls** with **Queue only** or **Existing Suno playlist**. Use **Add songs** for multiple links. Fairplay holds repeat requests until the previous track finishes. **Open control tabs** gives the Media Board a separate tab. Choose **Match song cover** to set visualizer colours from the art.

Community needs no desktop companion. Optional **Import and append** operates through the signed-in Suno website and can interact with a browser tab. The separate browser MCP diagnostic is experimental.

## Host 0.13.6

Sign in to GitHub with private Host access. For Suno playlist operations use the [companion bundled with Host](https://github.com/inaratalamasca/catnap-radio-hosting/tree/v0.13.6-host-preview/releases/host-0.13.6/extension/native). Host uses the AIU Uploader session for the Inbox and a personal casting key for Radio.

Use **Switch to After Party**, **Prepare After Party**, then **Start After Party** to keep the original Theatre tab. AP order changes trigger sync. Use **Retry song** for a stalled start. **Remove** leaves a submission pending and **Decline** sends a decision to the uploader.

For Suno word timing, rerun the bundled companion setup once if you are upgrading from a playlist-only version. Reloading the extension alone leaves the previous helper installed. You can also import timing from Catnap JSON, Enhanced LRC or ID3 SYLT in an MP3 without the helper.

Use **Open control tabs** to keep the Media Board separate. In **Presentation → Song backgrounds**, select a prepared scene, rotate stills and silent loops, or follow the song cues. Choose **Song artwork → Default** to keep the full cover and credits on screen. Scene generation and the permanent artist archive need separate studio tools. The extension can play saved sets on its own. See [screenshots by edition](DELIVERABLES.md).

## Earlier pilot

The [0.10.9 AIU pilot](https://github.com/inaratalamasca/catnap-radio-hosting/releases/tag/v0.10.9-host-preview) and its Windows setup remain available to authorized hosts.

## Release history

Earlier Lite, Theatre + Inbox, Inbox-only and Radio-only builds are in [Theatre release history](https://github.com/inaratalamasca/catnap-theatre/releases). [Earlier project release notes](https://github.com/inaratalamasca/catnap-studio/blob/c1d3e18/docs/RELEASES.md)
