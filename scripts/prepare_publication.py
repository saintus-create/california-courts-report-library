#!/usr/bin/env python3
"""Prepare crawler URLs and a static full-text search index for publication."""
import json
import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

OLD = "https://courtfiles-sgt4y8hc.manus.space"
PUBLIC = Path("public")


def words(value):
    normalized = unicodedata.normalize("NFKD", value)
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]{2,}", normalized.lower()))


def main():
    host = os.environ.get("SITE_URL") or os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")
    if not host:
        raise SystemExit("Set SITE_URL to the public site origin.")
    origin = host.rstrip("/")
    if not origin.startswith(("https://", "http://")):
        origin = "https://" + origin
    parsed = urlsplit(origin)
    if not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
        raise SystemExit("SITE_URL must be an origin without a path.")
    for path in PUBLIC.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".html", ".json", ".txt", ".xml", ".js", ".css"}:
            data = path.read_bytes()
            if OLD.encode() in data:
                path.write_bytes(data.replace(OLD.encode(), origin.encode()))

    catalog = json.loads((PUBLIC / "catalog.json").read_text(encoding="utf-8"))
    shards = defaultdict(lambda: defaultdict(list))
    for report in catalog["reports"]:
        page_path = PUBLIC / report["path"].lstrip("/")
        page = page_path.read_text(encoding="utf-8")
        structured = {
            "@context": "https://schema.org",
            "@type": "Report",
            "name": report["title"],
            "identifier": report["id"],
            "url": origin + report["path"],
            "isBasedOn": report["url"],
        }
        if report.get("text_available"):
            structured["encoding"] = {
                "@type": "MediaObject",
                "contentUrl": origin + report["text_url"],
                "encodingFormat": "text/plain",
                "description": "Reading aid. Verify against the official source PDF.",
            }
        encoded = json.dumps(structured, ensure_ascii=True).replace("<", "\\u003c")
        page = re.sub(r'<script id="report-structured-data" type="application/ld\+json">.*?</script>\n?', "", page, flags=re.S)
        page = page.replace("</head>", '<script id="report-structured-data" type="application/ld+json">' + encoded + '</script>\n</head>', 1)
        page_path.write_text(page, encoding="utf-8")
        if not report.get("text_available"):
            continue
        path = PUBLIC / report["text_url"].lstrip("/")
        text = path.read_text(encoding="utf-8")
        for word in words(report["title"] + "\n" + text):
            shards[word[:2]][word].append(report["id"])

    directory = PUBLIC / "search-index"
    directory.mkdir(exist_ok=True)
    for prefix, entries in shards.items():
        (directory / (prefix + ".json")).write_text(
            json.dumps(entries, ensure_ascii=True, separators=(",", ":")), encoding="utf-8")
    manifest = {
        "version": 1,
        "report_count": len(catalog["reports"]),
        "normalization": "NFKD, remove combining marks, lowercase, ASCII alphanumeric tokens of length 2 or more",
        "shards": sorted(shards),
        "shard_url_template": origin + "/search-index/{first-two-characters}.json",
        "format": "Each shard maps a complete token to an array of report IDs. Resolve IDs using catalog.json.",
        "catalog_url": origin + "/catalog.json",
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    index = PUBLIC / "index.html"
    page = index.read_text(encoding="utf-8")
    page = page.replace(
        '<label for="report-search">Search report titles</label>',
        '<label for="report-search">Search reports</label>',
        1)
    page = page.replace(
        '<span id="result-count"',
        '<select id="search-mode" aria-label="Search scope"><option value="title">Titles</option><option value="text">Full text</option></select><span id="result-count"',
        1)
    page = page.replace(
        '<a href="/catalog.json">JSON catalog</a>',
        '<a href="/catalog.json">JSON catalog</a><a href="/search-index/manifest.json">Search index</a>',
        1)
    index.write_text(page, encoding="utf-8")
    llms = PUBLIC / "llms.txt"
    guide = llms.read_text(encoding="utf-8")
    if "## Static full-text search index" not in guide:
        guide += (
            "\n## Static full-text search index\n\n"
            f"- [Index manifest]({origin}/search-index/manifest.json) describes token shards. "
            "Each shard maps complete normalized tokens to report IDs. Resolve IDs in the JSON catalog.\n"
        )
        llms.write_text(guide, encoding="utf-8")
    print(f"Prepared {len(catalog['reports'])} reports and {len(shards)} search shards for {origin}")


if __name__ == "__main__":
    main()
