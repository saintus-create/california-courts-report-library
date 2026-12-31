# California Courts Report Library

A simple, searchable static library of California Courts reports and a catalog of California Policy Lab public resources. The site is available at <https://courtfiles-sgt4y8hc.manus.space>.

## Contents

- `public/` — the complete prebuilt static site, including 592 report pages, 592 plain-text transcript files under `public/report-text/`, the CPL resource catalog, machine-readable JSON catalogs, `llms.txt`, and crawler metadata.
- `scripts/build_cpl_resources.py` — the builder for the CPL catalog.
- `scripts/build_transcripts.py` — the resumable transcript exporter and OCR builder for reports that are scans.

The report pages expose transcripts directly in the page body and link to a plain-text download. The JSON report catalog provides each report's text URL and extraction method. 473 reports use native PDF text; 119 scan-only reports use Tesseract OCR. OCR can contain recognition errors, so all transcripts are reading aids, not official replacements. The original California Courts PDFs remain linked as authoritative sources. The CPL directory lists public resource descriptions and official links; it does not mirror restricted or sensitive underlying datasets.

## Preview locally

From the repository root, run:

```sh
python3 -m http.server 8000 --directory public
```

Then open <http://localhost:8000>.
