# Catnap Theatre brochure source

The public home is https://catnapradio.com/theatre/. The feature page and two install guides live in `website/theatre/`. Keep versions and download details in the install guides. The short poster and PDF describe the experience. They point people back to the site for current information.

## Refresh the share preview

Edit `poster.html` and render at 1600 × 840. Put the new JPEG in `website/theatre/media/` with a fresh dated filename. Update the page’s `og:image` and `twitter:image` to that absolute URL. Keep the canonical page URL stable. Verify the image URL from the public site after publishing. Discord may retain cards it already cached.

`booklet.html` is the optional dark PDF source. Keep it versionless and label plans as plans. The two files use the public site media directory. Recent UI examples use packaged controls populated with demo data.

## Downloads

The [Community guide](https://catnapradio.com/theatre/install/community/) links the current public ZIP and GitHub release. The [Host guide](https://catnapradio.com/theatre/install/host/) links the matching AIU pilot ZIP and optional Suno setup. Check that the visible version matches the archive manifest and the GitHub tag before changing the links.

Suno MCP access and the companion apply to playlist calls. The Catnap relay serves Radio listeners. The public pages can be deployed as static files.
