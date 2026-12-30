# Requested scope and project allocation

> Current previews are [Community 0.11.5 and Host 0.13.6](RELEASES.md). Earlier version numbers below describe their original milestones.

Source: Ina's ongoing Catnap Theatre/Catnap Studio requests; updated November 16, 2026. This is a scope ledger, not a full acceptance claim. Theatre Lite 0.5.0 stays separate and active with unchanged presentation-only files and no Inbox/helper setup. The AIU Inbox edition owns the optional managed workflow. The 0.8.2 public preview retains managed inbox/playlists and mixed-source playback. After 0.6.4 quiet Load succeeded but Play timed out, the 0.6.5 retry reported “Target matched, audio not found”. With the 0.6.6 active-music/silent-helper correction, the host confirmed the standalone sequence Play song 1 → held ending → Load Next paused → Play song 2. That trial exposed missing managed lyrics; the 0.6.7 host retry still showed missing lyrics after Reload. On November 16, the host confirmed manual 0.6.10 activation in Dev1, working status indicators and managed lyrics. The repeated-click intake fix and playlist updates remain pending a real check. Version 0.6.9 adds grouped Presentation/Inbox controls, explicit queue-source labels and readable submission counts. Mixed-source, AP, advanced live integration and Discord/HQ checks remain separate. See [current versions](RELEASES.md) for public versus private availability.

The host confirmed working **0.8 Radio broadcasting on November 16** after an initial startup timeout; its cause remains unproven. Fair rotation, playlist ordering, manual Decline, the 0.8.2 hotfixes and advanced live acceptance still require their own rehearsal.

| Request | Owner / planned acceptance |
| --- | --- |
| Separate Theatre Lite and AIU Inbox editions | Keep Lite 0.5.0 unchanged and current for ordinary/non-AIU hosts, with no Inbox or playlist helper; AIU Inbox retains the labeled readiness dots/per-step status introduced in 0.6.10 and keeps ordinary-use indicators grey/inactive; Dev1 activation/status indicators and managed lyrics confirmed November 16; broader workflow checks remain separate |
| Radio-only and compact 0.8.2 controls | Suno/AIU party source-only On Air, green AIU logo, single gear → Presentation → Radio/Inbox, mode-aware error status and YouTube window view/red badge/Loaded staging; no actual 0.8.2 host acceptance yet |
| 0.8.2 presentation fixes | Visible rows stay in place through selection, replay and completion; playback history stays separate. A visible Exit video button leaves full-window video while playing; Theatre can reopen while publishing. New real host checks pending |
| Fair queue and manual Decline | Explicit host order/Hold/Release, one repeat admitted at the ready tail after actual completion, verified managed playlist projection and confirmed manual Decline; real provider acceptance pending |
| Standalone works without AI/bot/server | Theatre Lite; load unpacked, play native Suno with backend unreachable |
| Minimal two-panel view | Theatre; small header, large contained art, readable lyrics, bottom transport |
| Optional playlist/art/lyrics layout | Theatre; bounded visible playlist, current highlight, no false complete-list claim |
| More layouts later | Theatre; settings/layout abstraction, avoid free-form layout support initially |
| Approximate time-based lyric scroll | Theatre; pause-aware, manual wheel/touch correction, reset on track changes |
| Font size and optional metadata stripping | Theatre; preserve raw text; toggle re-renders without destructive editing |
| Missing/odd-character lyric recovery | Theatre; matching song identity, safe text rendering, bounded retry, explicit unavailable state |
| Maximum non-cropped art and animated Suno art | Theatre; contain sizing, current-song video only, muted and still fallback |
| Art-only presentation | Theatre; selected mode, transport remains reachable |
| Intuitive local storage | Theatre; explain settings vs temporary media, explicit picker and recovery |
| Waiting/pre-show/after-show with AIU radio | Theatre; future lounge mode, deliberate audio-source switch to prevent double audio |
| User playlist instead of radio | Theatre; planned optional lounge source; preserve native account boundary |
| Next listening-party schedule | Theatre/hosting; use verified source, timezone/DST handling, unavailable state |
| Warning/message/intake banners and typed text | Theatre; optional control-panel-operated GIF/banner overlays where feasible, expiry/clear; advanced avatar library/stage is not a standalone requirement |
| Live updating playlist with current marker and selection | Theatre; do not refresh playing page; virtualized list limits disclosed; test native action readback |
| Managed Suno/YouTube playback | Theatre 0.8.2 preview; YouTube-only entries retained without placeholders and preferred when both links are supplied; respect embed/autoplay restrictions; live transitions still need rehearsal |
| YouTube in a physical Suno placeholder | Legacy hosting only; explicit slot mapping and source handoff remain separate from new managed external entries |
| Separate operator controls | Grouped Presentation and Inbox controls with matching button styles, explicit Inbox Show/Suno Playlist labels and Pending/held/read-time summary; private advanced Host Controls 0.4.8 coordinates Managed versus deliberately selected Legacy ownership |
| User background/logo customization | Theatre; bounded styling, validated local assets, simple reset |
| AIU + Created by Catnap Radio on every layout | Theatre; AIU branding inclusion approved; preserve attribution on each layout and separate branding rights |
| Private Chrome distribution, Firefox bonus | Theatre; test first, prepare listing/privacy/screenshots; separate Firefox acceptance |
| Uploader warning overlays and broader support banners | Timed warning flags on load/advance in the 0.6.10 managed preview; optional bot chat warnings and verified regional support templates remain advanced work |
| Playlist media/avatar dock, Jah reactions and Ina emotion puppet | Advanced Hosting; substantial stage sized alongside large art/lyrics and 3–5 playlist entries, long-loop instrument/dance library, emotion variants and avatar/GIF zoom; optional Jah selection; live MMD/RP/VRC-style insertion is Studio research |
| Full host and uploader workflow | Managed queue preview is deterministic without an LLM; full advanced hosting additionally prepares playlist artwork and reviewed dark cue PDFs. Supported uploader API/MCP cooperation remains future work |
| Better Discord + web audio | Simulcast research; measured latency/sync, no duplicate listening path |
| OBS-like studio or OBS setup integration | Studio research; favor proven capture/encoding components first |
| Kraesk review after October 25 | Local evidence report; exact history and provenance, no unsupported authorship claims |
| GitHub organization and local cleanup | Public Theatre/overview/guide; private hosting/simulcast source; scoped releases, preserved operating files and private-data guards |

The 0.8.1 host follow-up found that ordinary Suno selections stayed in place, but a paired YouTube entry still reached the top, apparently after completion. The host also could not find the full-window video exit before it ended. The 0.8.2 changes address those remaining cases; their live acceptance is pending.

## Not part of setup acceptance

Chrome Store approval (the 0.5.0 beta is pending review), Firefox compatibility, provider streaming acceptance, long-running live watches and a complete new Studio application all need their own acceptance evidence. Do not label roadmap stubs as released products.
