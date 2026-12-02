"""Writes a page with the pilot's sign-in QR (and a plain app QR as a backup), for the phone's Camera to scan.

    uv run --with segno python apps/server/scripts/pilot_qr.py <exp-signin-link> <out.html>
"""
import html
import sys
from urllib.parse import urlsplit

import segno

link, out = sys.argv[1], sys.argv[2]
parts = urlsplit(link)
app = f"{parts.scheme}://{parts.netloc}"


def svg(text: str) -> str:
    return segno.make(text, error="m").svg_inline(scale=8, border=2, dark="#000", light="#fff")


page = f"""<!doctype html><meta charset="utf-8"><title>Pilot QR</title>
<style>body{{font-family:system-ui;margin:24px;background:#fff;color:#111}}
.row{{display:flex;gap:48px;flex-wrap:wrap;align-items:flex-start}}h2{{font-size:18px}}p{{max-width:420px;font-size:14px}}
code{{font-size:11px;word-break:break-all}}</style>
<h1>SyllaByte pilot</h1>
<div class="row">
<div><h2>Scan this to start</h2>{svg(link)}
<p>Scan with the iPhone Camera and tap "Open in Expo Go". The app opens signed in. The code signs in once; after that,
scanning it again just opens the app.</p></div>
<div><h2>Backup: open the app only</h2>{svg(app)}
<p>If the phone is already signed in, or the code above was already used, scan this one.</p>
<p><code>{html.escape(app)}</code></p></div>
</div>"""
with open(out, "w") as f:
    f.write(page)
print(out)
