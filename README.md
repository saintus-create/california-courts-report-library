# California Courts Report Library

A simple, searchable static library of California Courts reports and a catalog of California Policy Lab public resources. The site is available at <https://courtfiles-sgt4y8hc.manus.space>.

## Contents

- `public/` — the complete prebuilt static site, including 592 report pages, the CPL resource catalog, machine-readable JSON catalogs, `llms.txt`, and crawler metadata.
- `scripts/build_cpl_resources.py` — the builder for the CPL catalog.

The report pages link to the official California Courts PDFs. Extracted text is a reading aid, not an official replacement. The CPL directory lists public resource descriptions and official links; it does not mirror restricted or sensitive underlying datasets.

## Preview locally

From the repository root, run:

```sh
python3 -m http.server 8000 --directory public
```

Then open <http://localhost:8000>.