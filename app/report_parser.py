from __future__ import annotations

from pathlib import Path
import re
import pandas as pd

try:
    import pdfplumber
except Exception:  # pragma: no cover
    pdfplumber = None


RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")

KEYWORDS = [
    "Malleswaram",
    "Malleshwaram",
    "transformer",
    "distribution transformer",
    "DTC",
    "feeder",
    "energy audit",
    "AT&C loss",
    "distribution loss",
    "street light",
    "domestic",
    "commercial",
    "tariff",
    "time of day",
]


def _clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text


def extract_report_snippets(raw_dir: Path = RAW_DIR, processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    processed_dir.mkdir(parents=True, exist_ok=True)

    rows = []

    pdf_files = sorted([p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"])

    if not pdf_files or pdfplumber is None:
        out = pd.DataFrame(columns=["source_file", "page", "keyword", "snippet"])
        out.to_csv(processed_dir / "report_snippets.csv", index=False)
        return out

    for pdf_path in pdf_files:
        try:
            with pdfplumber.open(pdf_path) as pdf:
                for page_index, page in enumerate(pdf.pages, start=1):
                    text = _clean_text(page.extract_text() or "")
                    if not text:
                        continue

                    lowered = text.lower()

                    for keyword in KEYWORDS:
                        key = keyword.lower()
                        idx = lowered.find(key)
                        if idx == -1:
                            continue

                        start = max(0, idx - 180)
                        end = min(len(text), idx + 420)
                        snippet = text[start:end]

                        rows.append(
                            {
                                "source_file": pdf_path.name,
                                "page": page_index,
                                "keyword": keyword,
                                "snippet": snippet,
                            }
                        )
        except Exception as exc:
            rows.append(
                {
                    "source_file": pdf_path.name,
                    "page": "",
                    "keyword": "parse_error",
                    "snippet": f"Could not parse PDF: {exc}",
                }
            )

    result = pd.DataFrame(rows, columns=["source_file", "page", "keyword", "snippet"])
    result.to_csv(processed_dir / "report_snippets.csv", index=False)
    return result
