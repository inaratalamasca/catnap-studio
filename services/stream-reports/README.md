# Catnap Stream Check inbox

A host chooses **Send report** in the browser or Windows checker and gets a receipt code. Reports remain on the Catnap server for 14 days. **Save a copy** stays local. The checker measures diagnostic signals and never captures audio or Discord media packets.

## Read a report

Use the existing admin connection to Armin. The website has no public read endpoint. On the server:

```sh
docker exec catnap-stream-reports python /app/stream_reports.py recent --limit 5
docker exec catnap-stream-reports python /app/stream_reports.py get RECEIPT_CODE
```

Start with the newest receipt if a host just sent one. If several were received around the same time, use the host's receipt code. Compare the readings immediately before and after each marked glitch against that report's baseline. A listener mark can lag the actual event. Browser reports cover public HTTPS checks. Windows also reports PC load, ICMP and audio device changes. Neither can see the Discord media path.

## Run and test

On the host, place the Compose file and `stream_reports.py` in a private application directory. Create its `data/` directory with mode 0700 and owner `65532:65532`. Run `docker compose up -d` in that directory and use `docker compose up -d --force-recreate` after replacing the mounted source file. Leave the report data directory in place across upgrades. The container uses the site's private Docker network and publishes no host port. Forward only `POST /theatre/stream-check/api/reports` to `/reports`. The service expects JSON with a content length. Configure the proxy for a 4 MiB body limit, buffered requests, short timeouts, and a submission rate limit. Strip cookies and forwarding headers. The service accepts the Catnap origin for browser uploads and requests with no Origin header for the desktop app. Keep `/data` outside the site document root and available only to the service and administrator.

The service stores timestamps, receipts and validated diagnostic fields. It discards extra client fields, keeps no application access log, and removes expired reports from its SQLite store. Ordinary upstream web infrastructure can still have access logs. The browser gets a receipt plus status only. Recent receipts and report details are available through local container administration.

```sh
python3 -m unittest discover -s services/stream-reports
```

## Mark-time checks

Host and Listener pages send an empty mark request and receive a temporary reference. The report inbox looks up that reference and attaches the closest server sample. A local browser JSON download includes browser readings and mark times. Catnap server observations are available in the sent report. Pending mark references expire after three hours.

Run `bash collect-stream-health.sh APP_DIRECTORY` every minute on Armin. Install it and `collect_stream_health.py` beside the Compose file. Create `telemetry/` owned by `root:65532` with mode 0750. The report container mounts it read-only. Keep Docker access on the host collector.

Forward only `POST /theatre/stream-check/api/marks` to `/marks` with the same header stripping and timeout policy as reports, a separate rate limit, and a 1 KiB request limit. The marks route accepts only an empty JSON object. The service labels unavailable or stale samples and attaches categorized radio events within two minutes of the receipt of a mark. If another sample is already available by the time the report is sent, the report can also include events just after the mark.

SmokePing is Armin’s view of each route. Its five-minute intervals can average out a short glitch. A radio source can be off air during a Discord or Twitch show. Provider status can lag a regional or session problem. Suno, YouTube and AIU Uploader checks only measure how their public pages respond. Sign-in, media decode and upload success require separate evidence. Optional WebRTC imports include allowlisted metrics from supported streaming sites, with approximate timestamps labeled if the file lacks aligned timing.

## Artemis and correlated reports

The Linux checker posts to the same reports URL with a separately provisioned `X-Catnap-Collector-Key`. Use 32 random bytes represented by 64 lowercase hex digits. Store them in `telemetry/linux-upload-key` owned by `root:65532` with mode 0640. Forward this header only on the reports route. The Linux report uses its own bounded inbox capacity and a bounded ZIP stored privately with the receipt. Reads require local administration. Ordinary browser and Windows reports keep their existing path.

The host collector also caches the AIU calendar on its existing schedule. Forward only GET and HEAD from `/theatre/stream-check/api/schedule` to `/schedule`. Its public response includes a show name, platform and scheduled start from the public calendar. The calendar publishes start times, so the checker suggests the latest relevant start within four hours. Times are interpreted as New York local time. An entered show name takes precedence.

```sh
docker exec catnap-stream-reports python /app/stream_reports.py events --minutes 120
docker exec catnap-stream-reports python /app/stream_reports.py get RECEIPT_CODE
docker exec catnap-stream-reports python /app/stream_reports.py archive RECEIPT_CODE /tmp/receipt.zip
```

Nearby marks from different receipts can be grouped within 90 seconds when their show and platform hints agree. A group's known reporter count uses short-lived random checker IDs. Reports from the same browser profile or Linux installation reuse its ID during the current 24-hour period. Older clients without an ID are counted separately as unidentified receipts. These groups represent likely overlaps.

## Local report watcher

Run `watch_stream_reports.py` beside the report service on Armin. Give it a dedicated
private `watch` directory beside the existing `data` directory. Run the scan once a
minute under Unraid's cron with an overlap lock.

```sh
python3 -B watch_stream_reports.py --data ./watch scan --inbox /mnt/user/Annex/Reading-Room/Mailboxes/Jah/Inbox
python3 -B watch_stream_reports.py --data ./watch pending
python3 -B watch_stream_reports.py --data ./watch status
python3 -B watch_stream_reports.py --data ./watch ack ALERT_ID
```

The watcher opens the report database read-only and keeps a separate private queue.
It files one plain Markdown note per qualifying finding in the existing Jah inbox.
The scanner looks at the last three hours. It flags nearby compatible marks from
different checker IDs, a relevant published media outage near a mark, repeated
failed Catnap web probes after a normal baseline, or a coincident Windows audio
device change. A single symptom submission or a repeat from the same checker does
not establish a shared incident. Two checker IDs can belong to one person.

The notes contain timestamps, receipt codes, bounded evidence and a follow-up
check. Raw Linux archives, submitted show text, reporter IDs and upload keys stay
out of the notes. A mailbox failure leaves the record queued for retry. The
reviewer can acknowledge a finding separately from filing; acknowledgment does
not touch the original receipts or the Annex reader's files.
