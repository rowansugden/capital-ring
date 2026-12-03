"""
`serve-site`: serve the built interactive map on localhost and open it in a browser.

A static file server and nothing more — the site has no server-side code, which is what lets the
same folder be put on any static host. It is needed at all only because a browser won't let a page
opened as a `file://` load its own data files. Run `build-site` first.

Usage:
    uv run serve-site
    uv run serve-site --port 8800 --no-open
"""

import argparse
import functools
import gzip
import mimetypes
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from capital_ring.paths import SITE_DIR

DEFAULT_PORT = 8765

# Worth compressing: the parks layer is several megabytes of GeoJSON, which gzips about five times
# over. Images are already compressed.
COMPRESSIBLE = (".geojson", ".json", ".js", ".css", ".html")

mimetypes.add_type("application/geo+json", ".geojson")


class SiteHandler(SimpleHTTPRequestHandler):
    """
    Serves the site folder, gzipping the text files when the browser accepts it, and logs quietly.
    """

    def do_GET(self):
        """
        Answer a text file with a gzipped body where possible; leave everything else to the base class.
        """

        path = Path(self.translate_path(self.path))
        accepts_gzip = "gzip" in self.headers.get("Accept-Encoding", "")
        if not (accepts_gzip and path.is_file() and path.suffix in COMPRESSIBLE):
            return super().do_GET()

        body = gzip.compress(path.read_bytes(), compresslevel=6)
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        # The data changes with every build, so never let a stale copy outlive one.
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

        return None

    def log_message(self, format, *args):
        """
        Log only failures, not every request for a tile of data.
        """

        if args and str(args[1])[:1] in {"4", "5"}:
            super().log_message(format, *args)


def main(argv=None):
    """
    Serve `--site-dir` until interrupted.
    """

    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[1])
    parser.add_argument("--site-dir", type=Path, default=SITE_DIR, help=f"the built site (default {SITE_DIR})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port to listen on (default {DEFAULT_PORT})")
    parser.add_argument("--no-open", action="store_true", help="don't open a browser")
    args = parser.parse_args(argv)

    if not (args.site_dir / "index.html").exists() or not (args.site_dir / "data" / "guide.json").exists():
        parser.error(f"no built site in {args.site_dir} — run `uv run build-site` first")

    handler = functools.partial(SiteHandler, directory=str(args.site_dir))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Serving {args.site_dir} at {url} — Ctrl-C to stop")
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
