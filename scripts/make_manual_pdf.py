"""Make docs/manual/DILAS-User-Manual.pdf from docs/manual/README.md.

Run from the repository root after changing the manual or its pictures:

    python scripts/make_manual_pdf.py

Needs pandoc, and Chromium or Chrome (its path can be given in the CHROME variable). The installer and the
release page carry this file, so commit it together with the change to the manual.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "docs" / "manual"
OUT = MANUAL / "DILAS-User-Manual.pdf"
ONLINE = "https://github.com/28thanujaya-hash/dr-dila/blob/main/docs/"
CSS = """
@page { size: A4; margin: 17mm 16mm 18mm; @bottom-center { content: counter(page); font: 9pt sans-serif; color: #555; } }
body { font: 10.5pt/1.45 'Segoe UI', Inter, 'Helvetica Neue', Arial, sans-serif; color: #1b2530; }
h1, h2, h3 { color: #12283f; break-after: avoid; }
h1 { font-size: 24pt; margin: 0; } h2 { font-size: 15pt; margin-top: 1.5em; }
a { color: #1f6a8a; text-decoration: none; }
img { max-width: 100%; max-height: 105mm; display: block; margin: .6em auto; border: 1px solid #cfd8de; break-inside: avoid; }
code { font-size: 9pt; background: #eef3f6; padding: 0 .25em; }
table { border-collapse: collapse; width: 100%; font-size: 9.5pt; }
td, th { border: 1px solid #cfd8de; padding: .35em .5em; text-align: left; vertical-align: top; }
tr, figure { break-inside: avoid; } hr { display: none; }
"""


def main() -> None:
    chrome = os.environ.get("CHROME") or next(filter(None, map(shutil.which, ("chromium", "google-chrome", "chrome"))), None)
    if not chrome:
        sys.exit("Chromium or Chrome was not found. Put its path in the CHROME variable.")
    text = (MANUAL / "README.md").read_text(encoding="utf-8")
    text = re.sub(r"\]\(\.\./", f"]({ONLINE}", text)  # pages outside the manual: link to them online
    with tempfile.TemporaryDirectory() as tmp:
        css, page = Path(tmp) / "style.html", Path(tmp) / "manual.html"
        css.write_text(f"<style>{CSS}</style>")
        subprocess.run(["pandoc", "-f", "gfm", "-t", "html5", "-s", "--embed-resources", "--resource-path", str(MANUAL),
                        "--metadata", "pagetitle=DILAS user manual", "-V", "document-css=false", "-H", str(css),
                        "-o", str(page)], input=text, text=True, encoding="utf-8", check=True)
        subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        "--generate-pdf-document-outline", f"--print-to-pdf={OUT}", page.as_uri()], check=True)
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
