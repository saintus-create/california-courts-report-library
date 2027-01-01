"""Prepare static discovery URLs for the deployment host."""
import os
from pathlib import Path

OLD = "https://courtfiles-sgt4y8hc.manus.space"
host = os.environ.get("SITE_URL") or os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or os.environ.get("VERCEL_URL")
if not host:
    raise SystemExit("Set SITE_URL to the public site URL.")
origin = host.rstrip("/")
if not origin.startswith(("https://", "http://")):
    origin = "https://" + origin
for path in Path("public").rglob("*"):
    if path.is_file() and path.suffix.lower() in {".html", ".json", ".txt", ".xml", ".js", ".css"}:
        data = path.read_bytes()
        if OLD.encode() in data:
            path.write_bytes(data.replace(OLD.encode(), origin.encode()))
print("Prepared discovery URLs for", origin)
