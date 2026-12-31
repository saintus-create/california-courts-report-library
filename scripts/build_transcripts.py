#!/usr/bin/env python3
"""Build visible report transcripts and plain-text sidecars from the static catalog.

Native transcript text is read from the existing static report HTML. Reports without
selectable text are screened by pdftotext, then downloaded from their official PDF URL
and OCRed with Tesseract when needed. Only standard-library Python and Poppler/Tesseract
command-line utilities are required.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
CATALOG_PATH = PUBLIC / "catalog.json"
TEXT_DIR = PUBLIC / "report-text"
OCR_SEPARATOR = "--- TRANSCRIPT TEXT ---\n"
USER_AGENT = "California-Courts-Report-Library-transcript-builder/1.0 (+https://courts.ca.gov/7466.htm)"
PRINT_LOCK = threading.Lock()
WORK_CACHE = Path(tempfile.gettempdir()) / "courtfiles-transcript-cache-v1"


def log(message: str) -> None:
    with PRINT_LOCK:
        print(message, flush=True)


def extract_pre_text(page_html: str) -> str:
    """Return the current static transcript body, with HTML entities decoded."""
    match = re.search(r"<pre(?:\s[^>]*)?>(.*?)</pre>", page_html, re.S | re.I)
    return html.unescape(match.group(1)).strip() if match else ""


def read_cached_transcript(record: dict) -> tuple[str, str] | None:
    """Reuse a complete sidecar after an interrupted run; --force-ocr discards it."""
    path = TEXT_DIR / f"{record['id']}.txt"
    if not path.is_file():
        return None
    try:
        content = path.read_text(encoding="utf-8")
        if OCR_SEPARATOR in content:
            header, text = content.split(OCR_SEPARATOR, 1)
            if "Extraction method: Tesseract OCR" in header:
                return "tesseract_ocr", text.strip()
            if "Extraction method: Native selectable text" in header:
                return "native_pdf_text", text.strip()
    except (OSError, UnicodeError):
        pass
    return None


def download_pdf(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*;q=0.8"})
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(request, timeout=90) as response, destination.open("wb") as output:
                first = response.read(16)
                if not first.startswith(b"%PDF-"):
                    raise ValueError(f"download did not begin with a PDF signature (HTTP {response.status})")
                output.write(first)
                shutil.copyfileobj(response, output)
            if destination.stat().st_size < 512:
                raise ValueError("downloaded PDF is unexpectedly small")
            return
        except Exception as exc:  # report per-record failure and continue through the catalog
            last_error = exc
            destination.unlink(missing_ok=True)
            if attempt < 3:
                time.sleep(attempt * 2)
    raise RuntimeError(f"PDF download failed after 3 attempts: {last_error}")


def cached_pdf(record: dict) -> Path:
    """Keep each official download in the temporary cache for native screening and OCR reuse."""
    WORK_CACHE.mkdir(parents=True, exist_ok=True)
    path = WORK_CACHE / f"{record['id']}.pdf"
    valid = False
    if path.is_file():
        with path.open("rb") as source:
            valid = source.read(8).startswith(b"%PDF-")
    if not valid:
        download_pdf(record["url"], path)
    return path


def extract_native_pdf_text(pdf: Path) -> str | None:
    """Try fast selectable-text extraction before rasterizing a PDF for OCR."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return None
    try:
        result = subprocess.run(
            [pdftotext, "-layout", "-enc", "UTF-8", str(pdf), "-"],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    text = result.stdout.decode("utf-8", "replace").strip()
    useful_chars = len(re.sub(r"\s", "", text))
    useful_words = len(re.findall(r"[\w]{2,}", text, re.UNICODE))
    return text if useful_chars >= 60 and useful_words >= 8 else None


def screen_native_text(record: dict) -> str | None:
    """Download one target and return selectable text if pdftotext finds a usable transcript."""
    pdf = cached_pdf(record)
    return extract_native_pdf_text(pdf)


def ocr_pdf(record: dict, dpi: int, psm: int, force: bool = False) -> tuple[str, str]:
    tesseract = shutil.which("tesseract")
    pdftoppm = shutil.which("pdftoppm")
    if not tesseract or not pdftoppm:
        raise RuntimeError("required command not found: " + ", ".join(name for name, path in (("tesseract", tesseract), ("pdftoppm", pdftoppm)) if not path))
    WORK_CACHE.mkdir(parents=True, exist_ok=True)
    checkpoint = WORK_CACHE / f"{record['id']}-{dpi}-psm{psm}.jsonl"
    if force:
        checkpoint.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"court-report-{record['id']}-") as temp:
        work = Path(temp)
        pdf = cached_pdf(record)
        native_text = extract_native_pdf_text(pdf)
        if native_text:
            log(f"{record['id']}: pdftotext found selectable text ({len(native_text):,} characters); skipping OCR")
            checkpoint.unlink(missing_ok=True)
            return "native_pdf_text", native_text
        prefix = work / "page"
        try:
            subprocess.run(
                [pdftoppm, "-jpeg", "-gray", "-r", str(dpi), "-jpegopt", "quality=75", str(pdf), str(prefix)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=3600,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("PDF page rendering exceeded the 60-minute limit") from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode("utf-8", "replace")[-500:]
            raise RuntimeError(f"pdftoppm failed: {detail}") from exc
        images = sorted(work.glob("page-*.jpg"))
        if not images:
            raise RuntimeError("PDF rendered no page images")
        completed_pages: dict[int, str] = {}
        if checkpoint.is_file() and not force:
            try:
                rows = checkpoint.read_text(encoding="utf-8").splitlines()
                if rows and json.loads(rows[0]) == {"url": record["url"], "dpi": dpi, "psm": psm}:
                    for row in rows[1:]:
                        item = json.loads(row)
                        completed_pages[int(item["page"])] = item["text"]
            except (OSError, ValueError, KeyError, TypeError):
                completed_pages = {}
        if not completed_pages:
            checkpoint.write_text(json.dumps({"url": record["url"], "dpi": dpi, "psm": psm}) + "\n", encoding="utf-8")
        pages: list[str] = []
        for index, image in enumerate(images, 1):
            if index in completed_pages:
                page_text = completed_pages[index]
                log(f"OCR {record['id']}: resumed page {index}/{len(images)}")
            else:
                started = time.monotonic()
                try:
                    result = subprocess.run(
                        [tesseract, str(image), "stdout", "-l", "eng", "--psm", str(psm)],
                        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180,
                        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                    )
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError(f"Tesseract timed out on page {index}/{len(images)}") from exc
                except subprocess.CalledProcessError as exc:
                    detail = (exc.stderr or b"").decode("utf-8", "replace")[-500:]
                    raise RuntimeError(f"Tesseract failed on page {index}/{len(images)}: {detail}") from exc
                page_text = result.stdout.decode("utf-8", "replace").strip()
                with checkpoint.open("a", encoding="utf-8") as output:
                    output.write(json.dumps({"page": index, "text": page_text}, ensure_ascii=False) + "\n")
                    output.flush()
                    os.fsync(output.fileno())
                log(f"OCR {record['id']}: page {index}/{len(images)} complete in {time.monotonic()-started:.1f}s")
            pages.append(f"[Page {index}]\n{page_text}" if page_text else f"[Page {index}]\n[No text recognized]")
        text = "\n\n".join(pages).strip()
        # Avoid declaring an empty or nearly empty OCR run searchable.
        if len(re.sub(r"\s", "", text)) < 20:
            raise RuntimeError(f"OCR output too short to treat as a transcript ({len(text)} characters)")
        return "tesseract_ocr", text


def txt_document(record: dict, method: str, text: str) -> str:
    title = record["title"].replace("\r", " ").replace("\n", " ")
    if method == "tesseract_ocr":
        method_label = "Tesseract OCR (English; generated from rendered PDF pages)"
        notice = "NOTICE: This is machine-generated OCR, not an official transcript. Recognition errors and layout loss are possible. Verify quotations, figures, and legal citations against the official PDF."
    else:
        method_label = "Native selectable text extracted from the source PDF"
        notice = "NOTICE: Text is a reading aid and may not preserve the source PDF layout. The linked source PDF is authoritative."
    return (
        f"Title: {title}\n"
        f"Report ID: {record['id']}\n"
        f"Source PDF: {record['url']}\n"
        f"Extraction method: {method_label}\n"
        f"{notice}\n\n"
        f"{OCR_SEPARATOR}{text.rstrip()}\n"
    )


def visible_transcript(method: str, text: str, record_id: str) -> str:
    text_link = f'<p class="text-download"><a href="/report-text/{record_id}.txt">Download plain-text transcript</a></p>'
    if method == "tesseract_ocr":
        heading = "OCR transcript (Tesseract)"
        note = ('<p class="note"><strong>Machine-generated OCR; not an official transcript.</strong> Recognition errors and layout loss are possible. Verify quotations, numbers, and citations against the official PDF.</p>')
        attr = ' data-extraction-method="tesseract_ocr"'
    else:
        heading = "Text transcript"
        note = ('<p class="note">Native selectable PDF text. This text may not preserve the original layout; use the embedded official PDF for the authoritative page layout.</p>')
        attr = ' data-extraction-method="native_pdf_text"'
    return f'<section class="transcript"{attr}><h2>{heading}</h2>{note}{text_link}<pre>{html.escape(text)}</pre></section>'


def update_page(record: dict, method: str, text: str | None, failure: str | None = None) -> None:
    page_path = PUBLIC / record["path"].lstrip("/")
    page = page_path.read_text(encoding="utf-8")
    report_id = record["id"]
    if text is not None:
        transcript = visible_transcript(method, text, report_id)
        pattern = re.compile(r'<(?:details|section)\s+class="transcript"[^>]*>.*?</(?:details|section)>', re.S)
        if pattern.search(page):
            page = pattern.sub(lambda _: transcript, page, count=1)
        else:
            insertion = re.compile(r"</section>\s*<section class=\"source\"", re.S)
            if not insertion.search(page):
                raise RuntimeError(f"{record['id']}: cannot locate transcript insertion point in report page")
            page = insertion.sub(lambda _: transcript + "\n<section class=\"source\"", page, count=1)
        if method == "tesseract_ocr":
            availability = f'OCR transcript available ({len(text):,} characters); generated by Tesseract and may contain errors.'
        else:
            availability = f'Text transcript available ({len(text):,} characters).'
    else:
        transcript = ('<section class="transcript" data-extraction-method="unavailable"><h2>Transcript unavailable</h2>'
                      f'<p>OCR could not produce a usable transcript for this report ({html.escape(failure or "unspecified error")}). '
                      f'This report is not searchable by transcript. The official PDF remains available below.</p><p class="text-download">'
                      f'<a href="/report-text/{report_id}.txt">Read transcript status (plain text)</a></p></section>')
        pattern = re.compile(r'<(?:details|section)\s+class="transcript"[^>]*>.*?</(?:details|section)>', re.S)
        if pattern.search(page):
            page = pattern.sub(lambda _: transcript, page, count=1)
        else:
            insertion = re.compile(r"</section>\s*<section class=\"source\"", re.S)
            if not insertion.search(page):
                raise RuntimeError(f"{record['id']}: cannot locate transcript insertion point in report page")
            page = insertion.sub(lambda _: transcript + "\n<section class=\"source\"", page, count=1)
        availability = "No usable transcript is available; OCR failed. The original official PDF remains available below."

    page = re.sub(r'<p class="availability">.*?</p>', lambda _: f'<p class="availability">{html.escape(availability)}</p>', page, count=1, flags=re.S)
    # A visible direct link makes the sidecar easy to use without changing the PDF controls.
    page = re.sub(r'\s*<a class="text-link"[^>]*>.*?</a>', "", page, flags=re.S)
    text_action = (f' <a class="text-link" href="/report-text/{report_id}.txt">Download plain text</a>'
                   if text is not None else f' <a class="text-link" href="/report-text/{report_id}.txt">Transcript status</a>')
    page = re.sub(r'(</p>)(?=\s*<section aria-labelledby="reader-heading")', lambda m: text_action + m.group(1), page, count=1)
    page_path.write_text(page, encoding="utf-8")


def update_llms(catalog: dict) -> None:
    path = PUBLIC / "llms.txt"
    content = path.read_text(encoding="utf-8")
    content = re.sub(r"- Each report page includes[^\n]*", "- Each report has a visible, crawler-readable transcript on its static HTML page and a plain-text sidecar at `/report-text/NNNN.txt`; use the catalog's `text_url`.", content, count=1)
    content = re.sub(r"- The JSON catalog at `/catalog.json`[^\n]*", "- The JSON catalog at `/catalog.json` lists all reports, source PDFs, HTML pages, plain-text transcript URLs, extraction methods, and status.", content, count=1)
    content = re.sub(r"- The text transcript may not preserve[^\n]*", "- Native text is extracted from selectable PDF text. OCR transcripts are machine-generated, may contain errors, and are not official; cite and verify against the original PDF.", content, count=1)
    content = re.sub(r"- Some image-only/scanned PDFs[^\n]*", "- If OCR cannot produce a usable transcript, the catalog marks that report unavailable and its page links to the official PDF.", content, count=1)
    if "## Plain-text transcripts" not in content:
        content = content.replace("## Report pages", "## Plain-text transcripts\n\n- [All report transcripts by stable ID](https://courtfiles-sgt4y8hc.manus.space/catalog.json) — use each record's `text_url`; a successful transcript is `/report-text/NNNN.txt`.\n\n## Report pages", 1)
    # The per-report entries already enumerate all pages and PDFs; add their sidecars.
    origin = catalog.get("site_origin", "https://courtfiles-sgt4y8hc.manus.space").rstrip("/")
    for record in catalog["reports"]:
        page_url = record.get("page_url", "")
        if not page_url:
            continue
        escaped_url = re.escape(page_url)
        if record.get("text_url"):
            label = "plain-text transcript" if record.get("text_available") else "transcript status (not searchable)"
            sidecar = f"[{label}]({origin}{record['text_url']})"
        else:
            sidecar = "plain text unavailable"
        pattern = re.compile(rf"(^- .*?\]\({escaped_url}\).*?)(\s+— .*?$)", re.M)
        def add_sidecar(match: re.Match) -> str:
            tail = re.sub(r"; (?:\[(?:plain-text transcript|transcript status \(not searchable\))\]\([^)]*\)|plain text unavailable)$", "", match.group(2).rstrip())
            return match.group(1) + tail + f"; {sidecar}"
        content = pattern.sub(add_sidecar, content, count=1)
    path.write_text(content, encoding="utf-8")


def validate(catalog: dict) -> tuple[dict, list[str]]:
    errors: list[str] = []
    counts = {"native_text": 0, "tesseract_ocr": 0, "unavailable": 0}
    reports = catalog.get("reports", [])
    if len(reports) != catalog.get("report_count"):
        errors.append(f"catalog count mismatch: report_count={catalog.get('report_count')} entries={len(reports)}")
    if len(reports) != 592:
        errors.append(f"expected 592 report entries; found {len(reports)}")
    for n, record in enumerate(reports, 1):
        expected_id = f"{n:04d}"
        if record.get("id") != expected_id:
            errors.append(f"catalog ordering/id mismatch at row {n}: {record.get('id')}")
        method = record.get("text_method", "unavailable")
        status = record.get("text_status")
        counts[method] = counts.get(method, 0) + 1
        sidecar = record.get("text_url")
        page_file = PUBLIC / record.get("path", "").lstrip("/")
        if not page_file.is_file():
            errors.append(f"{record['id']}: report HTML missing")
            continue
        page = page_file.read_text(encoding="utf-8")
        if '<details class="transcript"' in page:
            errors.append(f"{record['id']}: transcript remains collapsed")
        if method in ("native_pdf_text", "tesseract_ocr"):
            if status != "available" or not sidecar:
                errors.append(f"{record['id']}: searchable record lacks available status/text_url")
            elif not (PUBLIC / sidecar.lstrip("/")).is_file():
                errors.append(f"{record['id']}: sidecar missing: {sidecar}")
            if f'href="{sidecar}"' not in page:
                errors.append(f"{record['id']}: report page does not link to its sidecar")
            if "<pre>" not in page:
                errors.append(f"{record['id']}: transcript is not in initial HTML")
            if method == "tesseract_ocr" and "not an official transcript" not in page.lower():
                errors.append(f"{record['id']}: OCR disclaimer missing")
        else:
            if not sidecar or status not in ("failed", "unavailable"):
                errors.append(f"{record['id']}: unavailable transcript lacks failure status/text_url")
            elif not (PUBLIC / sidecar.lstrip("/")).is_file():
                errors.append(f"{record['id']}: failure-status sidecar missing: {sidecar}")
            if sidecar and f'href="{sidecar}"' not in page:
                errors.append(f"{record['id']}: report page does not link to its transcript status sidecar")
            if record.get("text_available"):
                errors.append(f"{record['id']}: unavailable transcript has text_available=true")
        if not record.get("url", "").startswith("https://courts.ca.gov/"):
            errors.append(f"{record['id']}: official source PDF link unexpectedly changed")
    if not (PUBLIC / "catalog.json").is_file() or not (PUBLIC / "llms.txt").is_file():
        errors.append("catalog.json or llms.txt missing")
    else:
        llms = (PUBLIC / "llms.txt").read_text(encoding="utf-8")
        origin = catalog.get("site_origin", "https://courtfiles-sgt4y8hc.manus.space").rstrip("/")
        if "## Plain-text transcripts" not in llms:
            errors.append("llms.txt is missing its plain-text transcript discovery section")
        for record in reports:
            text_url = record.get("text_url")
            if not text_url or f"{origin}{text_url}" not in llms:
                errors.append(f"{record['id']}: transcript/status sidecar is not discoverable in llms.txt")
    return counts, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6, help="maximum concurrent report downloads/OCR processes (default: 6)")
    parser.add_argument("--dpi", type=int, default=150, help="PDF render resolution for OCR (default: 150; lower is faster)")
    parser.add_argument("--psm", type=int, choices=(3, 6, 11), default=6, help="Tesseract page segmentation mode (default: 6, faster for block text)")
    parser.add_argument("--force-ocr", action="store_true", help="redo OCR even when a generated sidecar or page checkpoint exists")
    parser.add_argument("--native-only", action="store_true", help="download and screen pending PDFs with pdftotext without starting OCR")
    args = parser.parse_args()
    if args.workers < 1 or args.dpi < 100:
        parser.error("--workers must be positive and --dpi must be at least 100")

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    records = catalog["reports"]
    prepared: dict[str, tuple[str, str]] = {}
    targets: list[dict] = []
    failures: dict[str, str] = {}
    processed: set[str] = set()

    def save_catalog() -> None:
        temporary = CATALOG_PATH.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, CATALOG_PATH)

    def write_available(record: dict, method: str, text: str) -> None:
        report_id = record["id"]
        sidecar = TEXT_DIR / f"{report_id}.txt"
        temporary = sidecar.with_suffix(".txt.tmp")
        temporary.write_text(txt_document(record, method, text), encoding="utf-8")
        os.replace(temporary, sidecar)
        record.update({
            "text_available": True,
            "text_characters": len(text),
            "text_method": method,
            "text_status": "available",
            "text_url": f"/report-text/{report_id}.txt",
            "text_extraction_warning": (
                "Machine-generated Tesseract OCR; may contain recognition errors and layout loss; not an official transcript. Verify against the official PDF."
                if method == "tesseract_ocr" else ""
            ),
        })
        update_page(record, method, text)
        processed.add(report_id)
        WORK_CACHE.joinpath(f"{report_id}-{args.dpi}-psm{args.psm}.jsonl").unlink(missing_ok=True)

    def write_failure(record: dict, reason: str) -> None:
        report_id = record["id"]
        notice = (f"Title: {record['title']}\nReport ID: {report_id}\nSource PDF: {record['url']}\n"
                  "Extraction method: unavailable\nStatus: failed — no searchable transcript was produced. This file is a status notice, not report text.\n"
                  f"Reason: {reason}\n\nConsult the official source PDF above.\n")
        (TEXT_DIR / f"{report_id}.txt").write_text(notice, encoding="utf-8")
        record.update({
            "text_available": False,
            "text_characters": 0,
            "text_method": "unavailable",
            "text_status": "failed",
            "text_url": f"/report-text/{report_id}.txt",
            "text_extraction_warning": f"No searchable text was produced. {reason}",
        })
        update_page(record, "unavailable", None, reason)
        processed.add(report_id)
        save_catalog()

    for record in records:
        page_file = PUBLIC / record["path"].lstrip("/")
        page_html = page_file.read_text(encoding="utf-8")
        old_method = record.get("text_method")
        if record.get("text_available") and old_method != "tesseract_ocr":
            native = extract_pre_text(page_html)
            if native:
                prepared[record["id"]] = ("native_pdf_text", native)
                continue
        if not args.force_ocr:
            cached = read_cached_transcript(record)
            if cached:
                prepared[record["id"]] = cached
                continue
        targets.append(record)

    log(f"Catalog: {len(records)} reports; cached/native transcripts: {len(prepared)}; PDFs to check: {len(targets)}; workers: {args.workers}; OCR: {args.dpi} dpi, PSM {args.psm}")
    # Commit existing native HTML transcripts and previously completed OCR before starting long scans.
    for record in records:
        if record["id"] in prepared:
            method, text = prepared[record["id"]]
            write_available(record, method, text)
    save_catalog()

    if args.native_only:
        if not shutil.which("pdftotext"):
            log("pdftotext is not installed; native-only screening cannot run.")
            return 1
        found = 0
        attempted = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(screen_native_text, record): record for record in targets}
            for future in concurrent.futures.as_completed(futures):
                record = futures[future]
                attempted += 1
                try:
                    text = future.result()
                    if text:
                        write_available(record, "native_pdf_text", text)
                        save_catalog()
                        found += 1
                        log(f"Native text {attempted}/{len(targets)}: {record['id']} — {len(text):,} characters; OCR skipped")
                    else:
                        log(f"Native text {attempted}/{len(targets)}: {record['id']} — none; OCR required")
                except Exception as exc:
                    log(f"Native text {attempted}/{len(targets)}: {record['id']} — download/check failed: {exc}; will retry during OCR run")
        log(f"Native-only screening complete: {attempted} PDFs tested; {found} yielded usable selectable text; {attempted-found} still need OCR or retry.")
        return 0

    if targets and (not shutil.which("tesseract") or not shutil.which("pdftoppm")):
        missing = [name for name in ("tesseract", "pdftoppm") if not shutil.which(name)]
        for record in targets:
            reason = "required command not found: " + ", ".join(missing)
            failures[record["id"]] = reason
            write_failure(record, reason)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(ocr_pdf, record, args.dpi, args.psm, args.force_ocr): record for record in targets}
            completed = 0
            for future in concurrent.futures.as_completed(futures):
                record = futures[future]
                completed += 1
                try:
                    method, text = future.result()
                    write_available(record, method, text)
                    save_catalog()  # per-report checkpoint: interruption won't repeat this report's completed extraction
                    log(f"Completed {completed}/{len(targets)}: {record['id']} ({method}, {len(text):,} characters)")
                except Exception as exc:
                    reason = str(exc)
                    failures[record["id"]] = reason
                    write_failure(record, reason)
                    log(f"Failed {completed}/{len(targets)}: {record['id']}: {reason}")

    for record in records:
        if record["id"] not in processed:
            reason = failures.get(record["id"], "transcript extraction was not completed")
            failures.setdefault(record["id"], reason)
            write_failure(record, reason)
    save_catalog()
    update_llms(catalog)
    counts, errors = validate(catalog)
    log("Validation counts: " + ", ".join(f"{name}={counts.get(name, 0)}" for name in ("native_pdf_text", "tesseract_ocr", "unavailable")))
    log(f"Sidecar files: {len(list(TEXT_DIR.glob('*.txt')))}; bytes: {sum(p.stat().st_size for p in TEXT_DIR.glob('*.txt')):,}")
    if failures:
        log("OCR/extraction failures (not marked searchable):")
        for report_id, reason in sorted(failures.items()):
            log(f"  {report_id}: {reason}")
    if errors:
        log("VALIDATION ERRORS:")
        for error in errors:
            log("  " + error)
        return 1
    log("Validation passed: IDs/order, initial-HTML transcripts, sidecar/index links, status, OCR warnings, and official PDF provenance checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
