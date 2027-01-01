"""Correct known damaged catalog labels before building all published views.

The court's listing has contained these phrases too. The PDF text is left
untouched. The three dated titles below were checked against the source PDFs.
"""
import html
import json
import re

OVERRIDES = {
    "0073": "2025 Mental Health Diversion Data Summary Report (July)",
    "0126": "2021–22 Court Facilities Trust Fund Expenditures, as required under Government Code section 70352(c) (December)",
    "0156": "2020–21 Court Facilities Trust Fund Expenditures, as required under Government Code section 70352(c) (December)",
    "0453": "Report on Injuries from Skateboarding in Public Skateboard Parks (March 2011)",
    "0560": "Skateboarding Injuries in Public Skateboard Parks or Facilities (March 2002)",
}


def corrected_title(report):
    if report["id"] in OVERRIDES:
        return OVERRIDES[report["id"]]
    title = report["title"]
    for pattern, replacement in (
        (r"\bBudget and funding\b", "Budget"),
        (r"\bAdministration and technology\b", "Administration"),
        (r"\bCourt Facilities and court construction\b", "Court Facilities"),
    ):
        title = re.sub(pattern, replacement, title, flags=re.I)
    return title


def update_page(page, title):
    # Change only the page's metadata and labels. Preserve the PDF transcript.
    before, marker, after = page.partition('<section class="transcript"')
    esc = html.escape
    label = esc(title)
    short = esc(title if len(title) <= 75 else title[:75].rstrip() + "…")
    description = esc(("Read the California Courts report: " + title)[:155])
    keywords = esc(("California Courts, legislative report, Judicial Council, " + title)[:100])
    before = re.sub(r"<title>.*?</title>", lambda _: f"<title>{short} | California Courts Report Library</title>", before, count=1, flags=re.S)
    before = re.sub(r"<h1>.*?</h1>", lambda _: f"<h1>{short}</h1>", before, count=1, flags=re.S)
    before = re.sub(r'(<p class="official-title"><strong>Official title:</strong> ).*?(</p>)',
                    lambda m: m[1] + label + m[2], before, count=1, flags=re.S)
    def meta(m):
        tag = m[0]
        if re.search(r'(?:property|name)="(?:og:title|twitter:title)"', tag):
            value = short
        elif re.search(r'(?:property|name)="(?:description|og:description|twitter:description)"', tag):
            value = description
        elif 'name="keywords"' in tag:
            value = keywords
        else:
            return tag
        return re.sub(r'content="[^"]*"', lambda _: f'content="{value}"', tag, count=1)
    before = re.sub(r"<meta\b[^>]*>", meta, before)
    before = re.sub(r'(<iframe\b[^>]*?\btitle=")[^"]*(")', lambda m: m[1] + label + " — PDF document" + m[2], before, count=1)
    return before + marker + after


def normalize_metadata(public):
    catalog_path = public / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    changes = {}
    for report in catalog["reports"]:
        old = report["title"]
        title = corrected_title(report)
        if old == title:
            continue
        report["title"] = title
        changes[report["id"]] = title
        page = public / report["path"].lstrip("/")
        page.write_text(update_page(page.read_text(encoding="utf-8"), title), encoding="utf-8")
        if report.get("text_url"):
            sidecar = public / report["text_url"].lstrip("/")
            if sidecar.exists():
                text = sidecar.read_text(encoding="utf-8")
                text = re.sub(r"^Title: [^\n]*", lambda _: "Title: " + title, text, count=1)
                sidecar.write_text(text, encoding="utf-8")
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    guide_path = public / "llms.txt"
    guide = guide_path.read_text(encoding="utf-8")
    lines = []
    for line in guide.splitlines(keepends=True):
        match = re.match(r"- \[.*?\]\([^)]*/reports/(\d{4})\.html\)", line)
        if match and match[1] in changes:
            line = re.sub(r"^- \[.*?\]", lambda _: "- [" + changes[match[1]] + "]", line, count=1)
        lines.append(line)
    guide_path.write_text("".join(lines), encoding="utf-8")
    return len(changes)
