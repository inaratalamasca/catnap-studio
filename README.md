# Catnap Radio · Theatre and Studio

Run a listening party on desktop Chrome or Brave. Both Theatre editions combine a mixed-source queue, artwork, lyrics, visualizers, Media Board and optional Discord announcements. Studio is the project hub for the extensions, guides and website.

**[Listen](https://listen.catnapradio.com/) · [Browse shows](https://catnapradio.com/shows/) · [Theatre gallery](https://catnapradio.com/theatre/#whats-new) · [Downloads and checksums](docs/RELEASES.md)**

## Choose your Theatre

| Preview | Start here | What you can do |
| --- | --- | --- |
| [Community 0.11.5](https://github.com/inaratalamasca/catnap-theatre/releases/tag/v0.11.5-community-preview) · public | [Download ZIP](https://github.com/inaratalamasca/catnap-theatre/releases/download/v0.11.5-community-preview/Catnap-Theatre-Community-v0.11.5.zip) | Start with an empty queue or a Suno playlist. Paste links, manage requests with Fairplay and share a Catnap show page. Put controls and media in separate tabs and match visualizer colours to the song cover. |
| [Host 0.13.6](https://github.com/inaratalamasca/catnap-radio-hosting/releases/tag/v0.13.6-host-preview) · private | [Download ZIP](https://github.com/inaratalamasca/catnap-radio-hosting/releases/download/v0.13.6-host-preview/Catnap-Advanced-Theatre-Inbox-Dev-v0.13.6.zip) | Take AIU Inbox submissions, manage a Listening Party (LP) and switch to an After Party (AP) in the same Theatre tab. Sync playlist changes through the Suno MCP desktop companion and broadcast music with Radio. Add word highlighting, rotating backgrounds and colours sampled from the artwork. |

Extract the edition ZIP between shows. Enable **Developer mode** in Chrome or Brave’s Extensions page, choose **Load unpacked** and select the folder containing `manifest.json`. Host downloads require a GitHub account with access to the private repository.

![Host 0.13.6 with a full-size cover, queue, synced lyrics and waveform](website/theatre/media/artwork-stage-20261230.webp)

[Media Board stage map](website/theatre/media/stage-map-20261230.webp) · [Community cover colours](website/theatre/media/copper-tide-20261229.webp) · [Host setup and companion upgrade](https://catnapradio.com/theatre/install/host/)

**Replay a show in either edition.** Choose **Open a Catnap playlist**, preview the credits, art and running order, then select **Open in Theatre**. Holds and repeat requests carry over. Press **Play** to start. Reordering a replay leaves the original show and Suno playlist unchanged.

**Hosting a new show?** The public Catnap page follows the running order, including tracks from other providers. Check your host name before starting. In Community, **Import only** keeps Suno read-only. Optional creation and append use a signed-in Suno tab and can bring it into view.

**Listening?** Open the [web player](https://listen.catnapradio.com/) and tap Play. Live aims for low delay and Radio is buffered. In Discord, mute the shared stream’s audio and keep individual voices on.

## Projects

| Project | What it does |
| --- | --- |
| [Community Theatre](https://github.com/inaratalamasca/catnap-theatre) | Mixed-source show queue, playlist replay and presentation controls |
| [Advanced hosting](#advanced-hosting) | Host edition, show operations and optional integrations |
| [Catnap Simulcast](#audio-listener) | Music-only relay and web player, alongside separate Discord voices |
| [Catnap Studio](docs/ROADMAP.md) | Project overview, website and future Studio roadmap |

See [current releases](docs/RELEASES.md) for ZIPs, checksum links and access details.

## Advanced hosting

Host includes ordinary Suno playlist mode and managed LP/AP shows. AIU Inbox access uses the signed-in AIU Uploader. Managed Suno playlist changes require the local MCP companion and the host's own Suno authorization. Radio uses an individually issued casting key. Optional announcements use the selected Discord text tab and Chromium’s debugger permission to submit a message. [Host setup](https://catnapradio.com/theatre/install/host/)

Ina's **full hosting package** includes LP/AP playlists and artwork, LP artwork with the current artist lineup, and a dark LP cue PDF with artwork, summary/index and individual track cues/review. AP artwork normally has no fixed cast list or cue PDF. Normal AIU intake uses the uploader/inbox. Emergency or non-AIU chat intake is an explicit exception.

## Audio listener

The live listener is **0.1.7**, with larger artwork bounded to 400 pixels and responsive to the window. It offers stereo Opus Live audio with a **256 kbps target** and buffered **320 kbps MP3 Radio**. Current artwork/title, last played and upcoming context come from the publishing tab when available. A longer visible-playlist view can show estimates when timing is known; it is not Suno's complete internal queue. Radio audio can lag the displayed host metadata.

The existing listener metadata contract is Suno-based. Managed YouTube playback must not be advertised as a verified Suno now-playing entry. Broader mixed-source listener metadata and playback/HQ coexistence remain rehearsal work.

The host confirmed Android Radio continues through app switching and a short screen-lock test. Other devices, longer sessions, calls and Bluetooth still need their own checks. Mobile and network behavior vary; no exact universal latency is promised. The listener itself requires no publish key or Suno login.

## Roadmap and references

- [Current versions and release notes](docs/RELEASES.md)
- [Roadmap and remaining acceptance](docs/ROADMAP.md)
- [Complete requested scope](docs/REQUEST-SCOPE.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Hosting/cue workflow](docs/HOST-WORKFLOW.md)
- [Downloads, screenshots and evidence](docs/DELIVERABLES.md)
- [November 12 technical update](docs/UPDATES-2026-11-12.md)
- [GitHub, visibility and maintenance](docs/GITHUB-GUIDE.md)

## Use and sharing

First-party Catnap code and documentation use [PolyForm Noncommercial 1.0.0](LICENSE). Commercial use outside its permitted purposes requires separate written permission from Ina. [Branding and third-party rights](LICENSING.md) remain separate. No identity spreadsheet, inbox export, private research or deployment credentials are published here.

This repository's `website/` directory is the source for [CatnapRadio.com](https://catnapradio.com/). A source update and a deployed website are separate recorded steps. Use the versioned GitHub downloads above for these previews. There is no downloadable all-in-one Studio yet.
