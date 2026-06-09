from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import pandas as pd


RAW_DIR = Path("data/raw")


@dataclass
class LoadedTable:
    source_file: str
    dataframe: pd.DataFrame
    detected_columns: dict[str, str]
    warnings: list[str] = field(default_factory=list)
    is_sample: bool = False


@dataclass
class DataBundle:
    tables: list[LoadedTable]
    warnings: list[str]
    files_seen: list[str]

    @property
    def has_real_tables(self) -> bool:
        return any(not t.is_sample for t in self.tables)

    @property
    def has_any_tables(self) -> bool:
        return bool(self.tables)


COLUMN_HINTS = {
    "financial_year": ["financial_year", "financial year", "fin_year", "fy", "year"],
    "category": ["category", "consumer_category", "consumer category", "type"],
    "consumers": ["consumers", "consumer", "no_of_consumers", "number_of_consumers"],
    "units_consumed": [
        "units_consumed",
        "units consumed",
        "power_consumed",
        "power consumed",
        "consumption",
        "electricity_consumption",
        "kwh",
        "lakh_units",
        "units_consumed_lakh_units",
    ],
    "revenue_demand": ["revenue_demand", "revenue demand", "demand"],
    "revenue_collection": ["revenue_collection", "revenue collection", "collection"],
    "domestic": ["domestic"],
    "commercial": ["commercial"],
    "public": ["public"],
    "industry": ["industry", "industrial"],
    "street_light": ["street_light", "street light", "streetlight", "street lighting"],
    "public_water_works": ["public_water_works", "public water works", "water works"],
    "others": ["others", "other"],
    "total": ["total", "grand total"],
}


def normalize_column_name(name: object) -> str:
    text = str(name).strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_category(value: object) -> str:
    text = str(value).strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    replacements = {
        "street_lights": "street_light",
        "streetlighting": "street_light",
        "street_lightings": "street_light",
        "public_water_work": "public_water_works",
        "water_works": "public_water_works",
        "industrial": "industry",
    }
    return replacements.get(text, text)


def _detect_columns(columns: list[str]) -> dict[str, str]:
    detected: dict[str, str] = {}
    for canonical, hints in COLUMN_HINTS.items():
        for col in columns:
            if col in hints:
                detected[canonical] = col
                break
            if any(normalize_column_name(hint) == col for hint in hints):
                detected[canonical] = col
                break
    return detected


def _read_csv(path: Path) -> pd.DataFrame:
    attempts = [
        {"encoding": "utf-8"},
        {"encoding": "utf-8-sig"},
        {"encoding": "latin1"},
    ]
    last_error: Exception | None = None
    for kwargs in attempts:
        try:
            return pd.read_csv(path, **kwargs)
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Could not read CSV {path.name}: {last_error}")


def _read_excel(path: Path) -> pd.DataFrame:
    return pd.read_excel(path)


def load_raw_tables(raw_dir: Path = RAW_DIR) -> DataBundle:
    raw_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(
        [
            p
            for p in raw_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xls"}
        ]
    )

    loaded: list[LoadedTable] = []
    warnings: list[str] = []
    files_seen = [p.name for p in files]

    if not files:
        return DataBundle([], ["No CSV/XLSX files found in data/raw."], [])

    for path in files:
        try:
            if path.suffix.lower() == ".csv":
                df = _read_csv(path)
            else:
                df = _read_excel(path)

            if df.empty:
                warnings.append(f"{path.name}: file loaded but contains no rows.")
                continue

            df = df.copy()
            df.columns = [normalize_column_name(c) for c in df.columns]
            df = df.dropna(how="all")

            if "category" in df.columns:
                df["category"] = df["category"].map(normalize_category)

            detected = _detect_columns(list(df.columns))
            file_warnings = []

            if not detected:
                file_warnings.append("No known BESCOM-style columns detected.")

            is_sample = "sample" in path.name.lower() or "template" in path.name.lower()

            loaded.append(
                LoadedTable(
                    source_file=path.name,
                    dataframe=df,
                    detected_columns=detected,
                    warnings=file_warnings,
                    is_sample=is_sample,
                )
            )
        except Exception as exc:
            warnings.append(f"{path.name}: failed to load: {exc}")

    if not loaded:
        warnings.append("No usable tabular data loaded.")

    return DataBundle(loaded, warnings, files_seen)


def summarize_tables(bundle: DataBundle) -> pd.DataFrame:
    rows = []
    for table in bundle.tables:
        rows.append(
            {
                "source_file": table.source_file,
                "rows": len(table.dataframe),
                "columns": len(table.dataframe.columns),
                "detected_fields": ", ".join(sorted(table.detected_columns.keys())) or "none",
                "mode": "sample/template" if table.is_sample else "real/provided",
                "warnings": "; ".join(table.warnings),
            }
        )
    return pd.DataFrame(rows)


def combine_category_tables(bundle: DataBundle) -> pd.DataFrame:
    frames = []

    for table in bundle.tables:
        df = table.dataframe.copy()
        df["source_file"] = table.source_file
        df["is_sample"] = table.is_sample

        detected = table.detected_columns

        rename_map = {}
        for canonical in [
            "financial_year",
            "category",
            "consumers",
            "units_consumed",
            "revenue_demand",
            "revenue_collection",
        ]:
            if canonical in detected:
                rename_map[detected[canonical]] = canonical

        df = df.rename(columns=rename_map)

        # Wide format support: domestic/commercial/etc. as columns.
        wide_categories = [
            "domestic",
            "commercial",
            "public",
            "industry",
            "street_light",
            "public_water_works",
            "others",
        ]
        wide_present = [c for c in wide_categories if c in df.columns]
        if "category" not in df.columns and wide_present:
            id_vars = [c for c in ["financial_year", "year", "source_file", "is_sample"] if c in df.columns]
            melted = df.melt(
                id_vars=id_vars,
                value_vars=wide_present,
                var_name="category",
                value_name="units_consumed",
            )
            frames.append(melted)
            continue

        if "category" in df.columns:
            if "units_consumed" not in df.columns:
                numeric_cols = [
                    c for c in df.columns
                    if c not in {"financial_year", "category", "source_file", "is_sample"}
                    and pd.api.types.is_numeric_dtype(df[c])
                ]
                if numeric_cols:
                    df["units_consumed"] = df[numeric_cols[0]]

            keep = [
                c for c in [
                    "financial_year",
                    "category",
                    "consumers",
                    "units_consumed",
                    "revenue_demand",
                    "revenue_collection",
                    "source_file",
                    "is_sample",
                ]
                if c in df.columns
            ]
            frames.append(df[keep])

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames, ignore_index=True)

    if "category" in combined.columns:
        combined["category"] = combined["category"].map(normalize_category)

    for col in ["consumers", "units_consumed", "revenue_demand", "revenue_collection"]:
        if col in combined.columns:
            combined[col] = pd.to_numeric(combined[col], errors="coerce")

    return combined
