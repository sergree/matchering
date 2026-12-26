"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2027 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import os
import shutil
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

BASE = "https://sergree.github.io/matchering/"
SITE = Path("build/site")


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: set[str] = set()
        self.canonical: list[str] = []
        self.meta: dict[str, str] = {}
        self.scripts: list[str] = []
        self.clips: dict[str, list[str]] = {}
        self._clip = ""
        self._in_files = False
        self.preview = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "link" and attributes.get("rel") == "canonical":
            self.canonical.append(attributes["href"])
        if tag == "meta" and (name := attributes.get("name") or attributes.get("property")):
            self.meta[name] = attributes.get("content", "")
        if tag == "script" and (src := attributes.get("src")):
            self.scripts.append(src.partition("?")[0])
        if "data-preview" in attributes:
            self.preview = True
        if tag == "article" and "track" in attributes.get("class", "").split():
            self._clip = attributes.get("data-clip", "")
            if not self._clip or self._clip in self.clips:
                raise SystemExit("Expected a unique data-clip ID per track")
            self.clips[self._clip] = []
        elif tag == "p" and self._clip:
            self._in_files = "files" in attributes.get("class", "").split()
        elif tag == "a" and self._in_files:
            self.clips[self._clip].append(attributes.get("href", ""))
        for key in ("href", "src", "data"):
            if value := attributes.get(key):
                self.links.add(value)
        if attributes.get("property") == "og:image":
            self.links.add(attributes["content"].removeprefix(BASE))

    def handle_endtag(self, tag):
        if tag in {"p", "article"}:
            self._in_files = False
        if tag == "article":
            self._clip = ""


def check_landing(page: Page):
    if not page.clips:
        raise SystemExit("Expected at least one audio pair")
    targets_master = os.getenv("GITHUB_REF") == "refs/heads/master" or os.getenv("GITHUB_BASE_REF") == "master"
    if page.preview and targets_master:
        raise SystemExit("Replace the preview tracks before publishing the site")
    # The player uses the fallback links in DOM order for A and B
    for clip, links in page.clips.items():
        if links != [f"audio/{clip}-original.mp3", f"audio/{clip}-master.mp3"]:
            raise SystemExit(f"Check the original and master links for {clip}, in that order")
        for link in links:
            if not (Path("landing") / link).is_file():
                raise SystemExit(f"Missing source audio: {link}")
    for link in sorted(page.links):
        url = urlsplit(link)
        if url.scheme or url.netloc:
            continue
        target = SITE / url.path
        if target.is_dir():
            target /= "index.html"
        if not target.is_file() or not target.stat().st_size:
            raise SystemExit(f"Missing landing page asset or link target: {link}")
        if url.fragment and f'id="{url.fragment}"' not in target.read_text(encoding="utf-8"):
            raise SystemExit(f"Missing landing page link target: {link}")
    if 'href="../#listen"' not in (SITE / "docs/index.html").read_text(encoding="utf-8"):
        raise SystemExit("The quick start needs a link back to the audio player")
    print(f"Checked {len(page.clips)} audio pairs and both entry points")


def write_sitemap():
    # Only authored pages belong in search results, not Sphinx's generated indexes
    paths = [""] + [path.with_suffix(".html").as_posix() for path in sorted(Path("docs").rglob("*.rst"))]
    root = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    descriptions: set[str] = set()
    for path in paths:
        address = BASE + path.removesuffix("index.html")
        page = Page()
        page.feed((SITE / (path or "index.html")).read_text(encoding="utf-8"))
        if not path:
            check_landing(page)
        if page.canonical != [address] or page.meta.get("og:url") != address:
            raise SystemExit(f"Check the canonical and Open Graph URLs for {address}")
        if "noindex" in page.meta.get("robots", "").lower():
            raise SystemExit(f"Remove noindex or exclude {address} from the sitemap")
        description = page.meta.get("description", "").strip()
        if not description or description in descriptions:
            raise SystemExit(f"Expected a unique page description for {address}")
        descriptions.add(description)
        script = "docs/_static/analytics.js" if path else "analytics.js"
        if [urljoin(address, src) for src in page.scripts].count(BASE + script) != 1:
            raise SystemExit(f"Expected one analytics script on {address}")
        ET.SubElement(ET.SubElement(root, "url"), "loc").text = address
    ET.indent(root)
    ET.ElementTree(root).write(SITE / "sitemap.xml", encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    shutil.copytree("landing", SITE, dirs_exist_ok=True)
    if (SITE / "analytics.js").read_bytes() != (SITE / "docs/_static/analytics.js").read_bytes():
        raise SystemExit("Rebuild the documentation to update the analytics script")
    write_sitemap()
