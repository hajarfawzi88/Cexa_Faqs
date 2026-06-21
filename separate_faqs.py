#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
separate_faqs.py
----------------
Reads a multi-tab FAQ Excel workbook and writes ONE .jsonl file per brand tab
into a `faq_embeddings/` folder. Each line is a single FAQ record shaped for
embedding pipelines:

    {"brand_name": ..., "faq_id": ..., "question": ..., "answer": ..., "language": ...}

Behaviour (matches the original separation):
  * Every worksheet/tab = one brand. Empty tabs (e.g. "Sheet1") are skipped.
  * Title rows and header rows ("الاستفسار"/"الاجابة", "Private FAQ", ...) are skipped.
  * 2-column tabs  -> question (col A), Arabic answer (col B), language = "ar".
  * 3-column tabs  -> bilingual: each question becomes TWO records,
                      one Arabic (col B, language "ar") and one English (col C,
                      language "en"). The question cell is split by script so the
                      Arabic record gets the Arabic question text and the English
                      record gets the English question text.
  * faq_id restarts at 1 within each brand file.

Usage:
    python separate_faqs.py                      # auto-find the .xlsx next to this script
    python separate_faqs.py "myfile.xlsx"        # explicit input file
    python separate_faqs.py "in.xlsx" "out_dir"  # explicit input + output folder

Requires: openpyxl   ->   pip install openpyxl
"""

import os
import re
import sys
import json
import glob

try:
    import openpyxl
except ImportError:
    sys.exit("Missing dependency 'openpyxl'. Install it with:\n    pip install openpyxl")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Map known Arabic brand names -> ascii-safe filename slugs.
# Unknown brands fall back to an auto-generated slug.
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

# Rows whose first cell is one of these are header labels, not data.
HEADER_A = {"الاستفسار", "Private FAQ", "Public FAQ", "FAQ"}
# Rows whose second cell is one of these are header labels.
HEADER_B = {"الاجابة", "Arabic replies"}

AR_RE = re.compile(r"[؀-ۿ]")   # Arabic block
LAT_RE = re.compile(r"[A-Za-z]")          # Latin letters

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def clean(value):
    """Normalise a cell into a clean string (keeps internal newlines)."""
    if value is None:
        return ""
    s = str(value)
    s = s.replace("\xa0", " ").replace("‏", "").replace("‎", "")
    s = "\n".join(line.rstrip() for line in s.split("\n"))
    return s.strip()


def slugify(brand):
    """Filename-safe slug for a brand name."""
    if brand in SLUGS:
        return SLUGS[brand]
    slug = re.sub(r"[^A-Za-z0-9]+", "_", brand).strip("_")
    return slug or "sheet"


def split_question(text):
    """Split a bilingual question cell into (arabic, english) by line script."""
    ar_lines, en_lines = [], []
    for line in text.split("\n"):
        if AR_RE.search(line):
            ar_lines.append(line)
        elif LAT_RE.search(line):
            en_lines.append(line)
        elif line.strip():           # punctuation-only line -> keep for both
            ar_lines.append(line)
            en_lines.append(line)
    ar = "\n".join(ar_lines).strip()
    en = "\n".join(en_lines).strip()
    return (ar or text, en or text)


def find_input_file(explicit, base_dir):
    """Resolve the input .xlsx path."""
    if explicit:
        return explicit
    # Prefer the original known filename if present.
    known = os.path.join(base_dir, "ملف الاستفسارات الشائعه مع اجاباتها.xlsx")
    if os.path.exists(known):
        return known
    # Otherwise pick the first .xlsx in the folder (ignoring temp files).
    candidates = [p for p in glob.glob(os.path.join(base_dir, "*.xlsx"))
                  if not os.path.basename(p).startswith("~$")]
    if not candidates:
        sys.exit(f"No .xlsx file found in: {base_dir}\n"
                 f"Pass the path explicitly: python separate_faqs.py <file.xlsx>")
    return candidates[0]


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

def extract_sheet(ws):
    """Return (entries, is_bilingual) for one worksheet."""
    brand = ws.title.strip()
    rows = list(ws.iter_rows(values_only=True))

    # Detect bilingual layout: any data row with content in a 3rd column.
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
        if not b and not c:                       # title-only row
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


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    src = find_input_file(sys.argv[1] if len(sys.argv) > 1 else None, base_dir)
    out_dir = (sys.argv[2] if len(sys.argv) > 2
               else os.path.join(os.path.dirname(os.path.abspath(src)), "faq_embeddings"))
    os.makedirs(out_dir, exist_ok=True)

    print(f"Input : {src}")
    print(f"Output: {out_dir}\n")

    wb = openpyxl.load_workbook(src, data_only=True)

    print(f"{'BRAND':<22}{'FILE':<26}{'ENTRIES':<9}TYPE")
    total = 0
    for ws in wb.worksheets:
        brand = ws.title.strip()
        entries, bilingual = extract_sheet(ws)
        if not entries:
            print(f"{brand:<22}{'-':<26}{0:<9}SKIPPED (empty)")
            continue
        slug = slugify(brand)
        out_path = os.path.join(out_dir, f"{slug}.jsonl")
        with open(out_path, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        total += len(entries)
        print(f"{brand:<22}{slug + '.jsonl':<26}{len(entries):<9}"
              f"{'bilingual' if bilingual else 'ar-only'}")

    print(f"\nTOTAL ENTRIES: {total}")
    print(f"DONE. Files written to: {out_dir}")


if __name__ == "__main__":
    main()
