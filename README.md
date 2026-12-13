# Catnap Radio · projects and guides

Music tools for AI:Underground listening parties, with Ina & Len.

**[Listen](https://listen.catnapradio.com/) · [Catnap Theatre](https://catnapradio.com/theatre/) · [Get Community](https://catnapradio.com/theatre/install/community/) · [Host setup](https://catnapradio.com/theatre/install/host/)**

## Start here

- **Community 0.10.24** gives a Suno playlist a stage with artwork, lyrics, custom panel colours, four background visualizers and a filterable Media Board. Use the public working development build for desktop Chrome or Brave. [Install Community](https://catnapradio.com/theatre/install/community/)
- **Host 0.10.24** adds show controls, a mixed-source queue, the AIU Inbox, Radio broadcasting, Discord announcements and a show archive. Sign in to GitHub with access to the private Host repository to download the current Catnap preview. [Install Host](https://catnapradio.com/theatre/install/host/)
- **Listening?** Open the [web player](https://listen.catnapradio.com/) and tap Play. Live aims for low delay and Radio is buffered for mobile listening. In Discord, mute the shared stream's audio and keep individual voices on.
- **Creating an inbox playlist with an agent?** Verify tool access and start with one saved addition. [AIU inbox walkthrough](https://github.com/inaratalamasca/aiu-inbox-playlist-guide)

## Projects

| Project | What it does |
| --- | --- |
| [Community Theatre](https://github.com/inaratalamasca/catnap-theatre) | Standalone Suno presentation for desktop Chrome and Brave |
| [Advanced hosting](#advanced-hosting) | Host edition, show operations and optional integrations |
| [Catnap Simulcast](#audio-listener) | Music-only relay and web player, alongside separate Discord voices |
| [Catnap Studio](docs/ROADMAP.md) | Project overview, website and future Studio roadmap |

See [current releases](docs/RELEASES.md) for ZIPs, checksum links and access details.

## Advanced hosting

Host includes ordinary Suno playlist mode and optional managed LP/AP shows. AIU Inbox access uses the signed-in AIU Uploader. Suno playlist changes use the optional Suno companion and the host's own Suno authorization. Radio uses an individually issued casting key. Announcements uses a selected, signed-in Discord text channel. [Host setup](https://catnapradio.com/theatre/install/host/)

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

This repository's `website/` directory is the source for [CatnapRadio.com](https://catnapradio.com/). A source update and a deployed website are separate recorded steps. The install guides list the current ZIPs and show the Chrome Web Store as pending approval. There is no downloadable all-in-one Studio yet.
