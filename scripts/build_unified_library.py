"""Build the single-page library and a combined text export."""
import html
import json
from research_references import REFERENCES
from pathlib import Path


def esc(value):
    return html.escape(str(value), quote=True)


def build_unified(public: Path, origin: str):
    catalog = json.loads((public / "catalog.json").read_text(encoding="utf-8"))
    resources = json.loads((public / "cpl-resources.json").read_text(encoding="utf-8"))
    references = json.loads((public / "reference-index.json").read_text(encoding="utf-8")) if (public / "reference-index.json").exists() else []
    rows = []
    for report in catalog["reports"]:
        title = esc(report["title"])
        report_id = esc(report["id"])
        text_url = esc(report.get("text_url", ""))
        page_url = esc(report["path"])
        source = esc(report["url"])
        method = "OCR transcript" if report.get("text_method") == "tesseract_ocr" else "PDF text"
        pages = esc(report.get("pages", ""))
        available = bool(report.get("text_available"))
        search = esc(report["title"] + " " + report["id"])
        body = (
            f'<div class="inline-transcript" data-text-url="{text_url}" aria-live="polite">'
            '<p>Open this report to load its transcript.</p></div>'
            if available else '<p>Transcript unavailable. Use the official PDF below.</p>'
        )
        rows.append(
            f'<article id="report-{report_id}" class="library-item" data-kind="report" data-id="{report_id}" data-search="{search}">'
            f'<details><summary><span class="item-title">{title}</span>'
            f'<span class="item-meta">Court report {report_id} · {pages} pages'
            f'{" · " + method if available else ""}</span></summary>'
            f'<div class="item-body">{body}<p class="item-links">'
            f'<a href="{source}">Official PDF</a><a href="{page_url}">Permanent report link</a>'
            '</p></div></details></article>'
        )
    for ref in REFERENCES:
        related = " ".join(f'<a href="/#report-{i}">Report {i}</a>' for i in ref["related"])
        search = esc(" ".join(ref[k] for k in ("title", "summary", "category")))
        rows.append(
            f'<article class="library-item" data-kind="resource" data-search="{search}">'
            f'<details><summary><span class="item-title">{esc(ref["title"])}</span>'
            f'<span class="item-meta">Research reference · {esc(ref["category"])}</span></summary>'
            f'<div class="item-body"><p>{esc(ref["summary"])}</p>'
            f'<p class="item-links"><a href="{esc(ref["url"])}">Official source</a>{related}</p>'
            '<p class="note">Reference summary and source link. Full text has not been added.</p>'
            '</div></details></article>'
        )
    for ref in references:
        rid = esc(ref["id"])
        related = " ".join(f'<a href="/#report-{i}">Report {i}</a>' for i in ref["related"] if i.isdigit())
        rows.append(
            f'<article id="reference-{rid}" class="library-item" data-kind="reference" data-id="ref-{rid}" data-search="{esc(ref["title"])}">'
            f'<details><summary><span class="item-title">{esc(ref["title"])}</span>'
            '<span class="item-meta">Linked reference · extracted reading aid</span></summary>'
            f'<div class="item-body"><div class="inline-transcript" data-text-url="{esc(ref["text_url"])}"></div>'
            f'<p class="item-links"><a href="{esc(ref["url"])}">Original source</a>'
            f'<a href="{esc(ref["page_url"])}">Permanent reference link</a><a href="{esc(ref["final_url"])}">Retrieved source</a>{related}</p>'
            '<p class="note">Machine-extracted text. Verify against the source.</p></div></details></article>'
        )
    for resource in resources["resources"]:
        title = esc(resource["title"])
        category = esc(resource["category"])
        summary = esc(resource.get("summary") or resource.get("fallback") or "")
        note = esc(resource.get("access_note", ""))
        search = esc(" ".join(str(resource.get(k, "")) for k in ("title", "category", "summary", "fallback")))
        rows.append(
            f'<article class="library-item" data-kind="resource" data-search="{search}">'
            f'<details><summary><span class="item-title">{title}</span>'
            f'<span class="item-meta">California Policy Lab · {category}</span></summary>'
            f'<div class="item-body"><p>{summary}</p><p class="note">{note}</p>'
            f'<p class="item-links"><a href="{esc(resource["url"])}">Official resource</a></p>'
            '</div></details></article>'
        )

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>California Courts Report Library</title>
<meta name="description" content="Search and read California Courts reports and California Policy Lab public resources in one library.">
<link rel="canonical" href="{esc(origin)}/">
<meta property="og:type" content="website">
<meta property="og:title" content="California Courts Report Library">
<meta property="og:description" content="Search and read reports and public resources in one library.">
<meta property="og:url" content="{esc(origin)}/">
<meta property="og:image" content="{esc(origin)}/report-library-card.png">
<link rel="stylesheet" href="/styles.css">
</head>
<body>
<header class="site-header"><a class="brand" href="/">California Courts Report Library</a></header>
<main class="home unified-library">
<h1>California Courts Report Library</h1>
<p class="intro">Search the library and open any entry to read it here.</p>
<div class="unified-search">
<label for="library-search">Search the entire library</label>
<input id="library-search" type="search" placeholder="Search reports and resources…" autocomplete="off">
<p id="library-count" aria-live="polite">{len(rows)} entries</p>
</div>
<p class="library-actions"><a href="/library.txt" download>Download all library text (.txt)</a></p>
<p class="note">Report transcripts are reading aids. OCR may contain errors. Check the official PDF for authoritative wording and layout.</p>
<section id="library-list" aria-label="Library entries">
{chr(10).join(rows)}
</section>
</main>
<footer><details><summary>For AI and research tools</summary>
<p class="item-links"><a href="/library.txt">All library text</a><a href="/catalog.json">Report catalog</a><a href="/cpl-resources.json">Resource catalog</a><a href="/llms.txt">AI guide</a><a href="/sitemap.xml">Sitemap</a></p>
<p>California Policy Lab entries contain public descriptions and links only. Access to underlying datasets varies.</p>
</details></footer>
<script src="/unified.js" defer></script>
</body>
</html>
"""
    (public / "index.html").write_text(page, encoding="utf-8")
    with (public / "library.txt").open("w", encoding="utf-8") as output:
        output.write("California Courts Report Library\n")
        output.write("Transcripts are reading aids. Verify against the official source PDFs.\n\n")
        for report in catalog["reports"]:
            output.write(f"=== Report {report['id']}: {report['title']} ===\n")
            output.write(f"Page: {origin}{report['path']}\nSource: {report['url']}\n")
            if report.get("text_available"):
                with (public / report["text_url"].lstrip("/")).open(encoding="utf-8") as transcript:
                    for chunk in iter(lambda: transcript.read(65536), ""):
                        output.write(chunk)
            output.write("\n\n")
        output.write("=== Linked reference texts ===\n\n")
        for ref in references:
            output.write(f"=== {ref['title']} ===\nSource: {ref['url']}\n")
            output.write((public / ref["text_url"].lstrip("/")).read_text(encoding="utf-8"))
            output.write("\n\n")
        output.write("=== Research references (summaries and links) ===\n\n")
        for ref in REFERENCES:
            output.write(f"{ref['title']}\n{ref['url']}\n{ref['summary']}\n")
            output.write(f"Related reports: {', '.join(ref['related'])}\n\n")
        output.write("=== California Policy Lab public resources ===\n\n")
        for resource in resources["resources"]:
            output.write(f"{resource['title']}\n{resource['url']}\n")
            output.write(f"{resource.get('summary') or resource.get('fallback') or ''}\n")
            output.write(f"{resource.get('access_note', '')}\n\n")
