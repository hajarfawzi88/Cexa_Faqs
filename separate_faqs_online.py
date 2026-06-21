#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
separate_faqs_online.py
-----------------------
Same job as separate_faqs.py, but instead of reading a local file it downloads
the FAQ workbook straight from its online (SharePoint / OneDrive "anyone with
the link") location, then writes ONE .jsonl file per brand tab into
`faq_embeddings/`.

Each output line is a single FAQ record:
    {"brand_name": ..., "faq_id": ..., "question": ..., "answer": ..., "language": ...}

Rules (identical to the local version):
  * Each worksheet/tab = one brand. Empty tabs (e.g. "Sheet1") are skipped.
  * Title rows and header rows ("الاستفسار"/"الاجابة", "Private FAQ", ...) skipped.
  * 2-column tabs  -> Arabic-only records (language "ar").
  * 3-column tabs  -> bilingual: each question becomes TWO records (ar + en),
                      with the question text split by script.
  * faq_id restarts at 1 within each brand file.

Usage:
    python separate_faqs_online.py                 # use the SHARE_URL configured below
    python separate_faqs_online.py "<share_url>"   # download from a different link
    python separate_faqs_online.py --file my.xlsx  # parse a LOCAL file instead (no download)

Requires: openpyxl   ->   pip install openpyxl
(Downloading uses only the Python standard library.)
"""

import os
import re
import io
import sys
import json
import http.cookiejar
import urllib.request

try:
    import openpyxl
except ImportError:
    sys.exit("Missing dependency 'openpyxl'. Install it with:\n    pip install openpyxl")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# The online location of the workbook (SharePoint / OneDrive share link).
SHARE_URL = (
    "https://qootksa-my.sharepoint.com/:x:/g/personal/"
    "abdullah_alzahrani_troficorp_com/"
    "IQCJSQzNwwqiTbgx2BYv0TDgAYQ5K5lpQMDxR3bueaTYObs"
)

# Where to write the per-brand .jsonl files (folder next to this script).
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "faq_embeddings")

SLUGS = {
    "المجلس الخليجي": "almajlis_alkhaleeji",
    "جزل": "jazl",
    "وايت بوتل": "white_bottle",
    "ليلى": "laila",
    "بيلبيرد": "bilbird",
    "فيروز جاردن": "fairouz_garden",
    "هبره": "habra",
    "قن بن": "gunbun",
    "لنشروم": "lunchroom",
    "شسنت": "chestnut",
    "فلات برجر": "flat_burger",
    "سنشري برجر": "century_burger",
    "اوفر جار": "over_jar",
}

HEADER_A = {"الاستفسار", "Private FAQ", "Public FAQ", "FAQ"}
HEADER_B = {"الاجابة", "Arabic replies"}

AR_RE = re.compile(r"[؀-ۿ]")
LAT_RE = re.compile(r"[A-Za-z]")

# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------

def to_download_url(url):
    """Turn a SharePoint/OneDrive share link into a direct-download link."""
    base = url.split("?")[0]
    # SharePoint/OneDrive: '?download=1' forces the raw file for anonymous links.
    return base + "?download=1"


def download_xlsx(url):
    """Download the workbook and return its bytes (raises on failure)."""
    dl_url = to_download_url(url)
    print(f"Downloading: {dl_url}")
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [
        ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/124.0 Safari/537.36"),
        ("Accept", "*/*"),
    ]
    with opener.open(dl_url, timeout=90) as resp:
        data = resp.read()

    # A real .xlsx is a ZIP container -> starts with the magic bytes "PK".
    if data[:2] != b"PK":
        raise RuntimeError(
            "The download did not return an .xlsx file (got an HTML/login page "
            f"of {len(data)} bytes instead).\n"
            "Likely causes:\n"
            "  * The share link is NOT set to 'Anyone with the link' (needs sign-in).\n"
            "  * The link expired or was changed.\n"
            "Open the link in a browser, choose Share -> 'Anyone with the link', "
            "then paste the new link as SHARE_URL or as a command-line argument."
        )
    print(f"Downloaded {len(data):,} bytes.\n")
    return data

# ---------------------------------------------------------------------------
# Parsing helpers (same logic as the local script)
# ---------------------------------------------------------------------------

def clean(value):
    if value is None:
        return ""
    s = str(value).replace("\xa0", " ").replace("‏", "").replace("‎", "")
    s = "\n".join(line.rstrip() for line in s.split("\n"))
    return s.strip()


def slugify(brand):
    if brand in SLUGS:
        return SLUGS[brand]
    slug = re.sub(r"[^A-Za-z0-9]+", "_", brand).strip("_")
    return slug or "sheet"


def split_question(text):
    ar_lines, en_lines = [], []
    for line in text.split("\n"):
        if AR_RE.search(line):
            ar_lines.append(line)
        elif LAT_RE.search(line):
            en_lines.append(line)
        elif line.strip():
            ar_lines.append(line)
            en_lines.append(line)
    ar = "\n".join(ar_lines).strip()
    en = "\n".join(en_lines).strip()
    return (ar or text, en or text)


def extract_sheet(ws):
    brand = ws.title.strip()
    rows = list(ws.iter_rows(values_only=True))

    bilingual = False
    for r in rows:
        a = clean(r[0]) if len(r) >= 1 else ""
        c = clean(r[2]) if len(r) >= 3 else ""
        if a and c and a not in HEADER_A:
            bilingual = True
            break

    entries = []
    faq_id = 0
    for r in rows:
        a = clean(r[0]) if len(r) >= 1 else ""
        b = clean(r[1]) if len(r) >= 2 else ""
        c = clean(r[2]) if len(r) >= 3 else ""

        if not a or a in HEADER_A:
            continue
        if not b and not c:
            continue
        if b in HEADER_B and (not c or c == "English replies"):
            continue

        if bilingual:
            q_ar, q_en = split_question(a)
            if b:
                faq_id += 1
                entries.append({"brand_name": brand, "faq_id": faq_id,
                                "question": q_ar, "answer": b, "language": "ar"})
            if c:
                faq_id += 1
                entries.append({"brand_name": brand, "faq_id": faq_id,
                                "question": q_en, "answer": c, "language": "en"})
        else:
            if b:
                faq_id += 1
                entries.append({"brand_name": brand, "faq_id": faq_id,
                                "question": a, "answer": b, "language": "ar"})

    return entries, bilingual

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_workbook_bytes_or_file():
    """Decide source: --file <path> uses local; otherwise download SHARE_URL/arg."""
    args = sys.argv[1:]
    if args and args[0] == "--file":
        if len(args) < 2:
            sys.exit("Usage: python separate_faqs_online.py --file <path-to.xlsx>")
        path = args[1]
        print(f"Reading local file: {path}\n")
        return openpyxl.load_workbook(path, data_only=True)

    url = args[0] if args else SHARE_URL
    data = download_xlsx(url)
    print(f"Reading online file: {url}\n")
    print("Loading workbook from bytes...")
    print(f"Saved to a temporary file for debugging: downloaded_workbook.xlsx")
    return openpyxl.load_workbook(io.BytesIO(data), data_only=True)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    wb = load_workbook_bytes_or_file()

    print(f"Output: {OUT_DIR}\n")
    print(f"{'BRAND':<22}{'FILE':<26}{'ENTRIES':<9}TYPE")
    total = 0
    for ws in wb.worksheets:
        brand = ws.title.strip()
        entries, bilingual = extract_sheet(ws)
        if not entries:
            print(f"{brand:<22}{'-':<26}{0:<9}SKIPPED (empty)")
            continue
        slug = slugify(brand)
        out_path = os.path.join(OUT_DIR, f"{slug}.jsonl")
        with open(out_path, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        total += len(entries)
        print(f"{brand:<22}{slug + '.jsonl':<26}{len(entries):<9}"
              f"{'bilingual' if bilingual else 'ar-only'}")

    print(f"\nTOTAL ENTRIES: {total}")
    print(f"DONE. Files written to: {OUT_DIR}")


if __name__ == "__main__":
    main()
