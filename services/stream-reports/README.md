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
