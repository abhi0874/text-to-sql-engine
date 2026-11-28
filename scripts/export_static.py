"""Build a dependency-free recorded site; only public live configuration is emitted."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from text2sql.demo.replay import ROOT, load_bundle


def export(destination: Path, backend: str = "", site_key: str = "") -> None:
    if backend:
        u = urlsplit(backend)
        if (
            u.scheme != "https"
            or not u.hostname
            or not u.hostname.endswith(".onrender.com")
            or u.path
            or u.query
            or u.fragment
            or u.username
            or u.port
        ):
            raise ValueError("Explicit Render HTTPS origin required")
    if bool(backend) != bool(site_key):
        raise ValueError("Both public settings or neither required")
    sessions, digest = load_bundle()
    destination.mkdir(parents=True, exist_ok=True)
    assets = {
        "index.html",
        "style.css",
        "app.js",
        "recordings.js",
        "config.js",
        "live.js",
        "theme.js",
        "workspace.js",
        "schema.js",
        "static-recordings.js",
        "_headers",
    }
    if any(
        p.name not in assets or p.is_symlink() or not p.is_file()
        for p in destination.iterdir()
    ):
        raise ValueError(
            "Export directory contains unexpected files; use a clean directory"
        )
    records = {k: v.model_dump(mode="json") for k, v in sessions.items()}
    payload = {
        "bundle_sha256": digest,
        "sessions": [
            {"session_id": k, "title": v.title, "context_mode": v.context_mode}
            for k, v in sessions.items()
        ],
        "records": records,
    }

    def js(value: object) -> str:
        return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c")

    (destination / "recordings.js").write_text(
        "window.TEXT2SQL_RECORDINGS = " + js(payload) + ";\n"
    )
    (destination / "config.js").write_text(
        "window.TEXT2SQL_ONLINE = "
        + js({"api_base": backend, "turnstile_site_key": site_key})
        + ";\n"
    )
    for name in ("app.js", "theme.js", "workspace.js", "schema.js"):
        (destination / name).write_bytes((ROOT / "web" / name).read_bytes())
    (destination / "static-recordings.js").write_bytes(
        (ROOT / "deploy/site/static-recordings.js").read_bytes()
    )
    (destination / "style.css").write_text(
        (ROOT / "web/style.css").read_text()
        + "\n"
        + (ROOT / "deploy/site/live.css").read_text()
    )
    (destination / "live.js").write_bytes((ROOT / "deploy/site/live.js").read_bytes())
    html = (
        (ROOT / "web/index.html")
        .read_text()
        .replace("/demo/assets/", "./")
        .replace('href="/demo"', 'href="./"')
    )
    html = html.replace(
        '<script src="./local-recordings.js" defer></script>',
        '<script src="./recordings.js" defer></script>\n'
        '<script src="./static-recordings.js" defer></script>\n'
        '<script src="./config.js" defer></script>\n'
        '<script src="./live.js" defer></script>',
    ).replace("<!-- live-composer -->", (ROOT / "deploy/site/live.html").read_text())
    mode_start = html.index("<!-- mode-start -->")
    mode_end = html.index("<!-- mode-end -->") + len("<!-- mode-end -->")
    html = (
        html[:mode_start]
        + '<button id="choose-recorded" aria-pressed="true">Recorded playback</button>'
        + '<button id="open-live" aria-controls="live-panel" aria-expanded="false">'
        + "Restricted Live AI</button>"
        + html[mode_end:]
    )
    (destination / "index.html").write_text(html)
    frames = "https://challenges.cloudflare.com" if backend else "'none'"
    remote = " https://challenges.cloudflare.com" if backend else ""
    (destination / "_headers").write_text(
        "/*\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Referrer-Policy: no-referrer\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n"
        "  Cache-Control: public, max-age=0, must-revalidate\n"
        "  Content-Security-Policy: default-src 'self'; "
        f"script-src 'self'{remote}; frame-src {frames}; "
        f"connect-src 'self'{remote}{' ' + backend if backend else ''}; "
        "style-src 'self'; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("dist/pages"))
    parser.add_argument("--backend", default="")
    parser.add_argument("--site-key", default="")
    args = parser.parse_args()
    export(args.output, args.backend, args.site_key)
