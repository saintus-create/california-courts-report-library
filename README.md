# California Courts Report Library

Public site: https://california-courts-report-library.vercel.app/

A searchable static library of 592 California Courts reports and a catalog of California Policy Lab public resources.

## Published resources

- [Report library](https://california-courts-report-library.vercel.app/) with title and full-text search
- [Sitemap](https://california-courts-report-library.vercel.app/sitemap.xml) and [crawler permissions](https://california-courts-report-library.vercel.app/robots.txt)
- [Report catalog](https://california-courts-report-library.vercel.app/catalog.json) with report IDs, original PDF URLs, page URLs, transcript URLs and extraction methods
- [AI-readable guide](https://california-courts-report-library.vercel.app/llms.txt)
- [Full-text index manifest](https://california-courts-report-library.vercel.app/search-index/manifest.json) with token-shard URL template and report IDs
- [California Policy Lab resource catalog](https://california-courts-report-library.vercel.app/cpl-resources.json)

Report pages contain visible transcripts and link to plain-text sidecars and the official PDFs. The published pages also include Report JSON-LD. Of the 592 reports, 473 use native PDF text and 119 use Tesseract OCR. OCR may contain errors. Verify quotations and layout against the official PDFs. The CPL catalog links to public resource descriptions and official sources without mirroring restricted datasets.

## Publishing

Vercel builds the main branch using `vercel.json`. The build script `scripts/prepare_publication.py` rewrites discovery URLs to the configured site origin, adds report structured data and generates the static full-text index. Search matches complete normalized words and intersects multiple terms. The index is generated during the build and is not checked into Git.

## Local preview

For the source site, run `python3 -m http.server 8000 --directory public`.

To preview the published build including full-text search, run the following from the repository root.

```sh
mkdir -p work/preview
cp -R public work/preview/
(cd work/preview && SITE_URL=http://localhost:8000 python3 ../../scripts/prepare_publication.py)
python3 -m http.server 8000 --directory work/preview/public
```

## Source files

- `public/` contains the static pages, transcripts and catalogs.
- `scripts/build_cpl_resources.py` builds the CPL catalog.
- `scripts/build_transcripts.py` exports transcripts and OCRs scanned reports.
- `scripts/prepare_publication.py` prepares the production discovery metadata and search index.
