from __future__ import annotations

import pandas as pd


DEFAULT_CATEGORY_WEIGHTS = {
    "domestic": 0.48,
    "commercial": 0.24,
    "street_light": 0.05,
    "public_water_works": 0.05,
    "public": 0.04,
    "industry": 0.06,
    "others": 0.08,
}


ZONE_CATEGORY_MAP = {
    "Residential": "domestic",
    "Commercial": "commercial",
    "Mixed": "commercial",
    "Public Infrastructure": "public_water_works",
    "Public-Commercial": "public",
    "Street Lighting": "street_light",
    "Market": "commercial",
}


def compute_category_weights(category_df: pd.DataFrame) -> tuple[dict[str, float], pd.DataFrame, list[str]]:
    warnings: list[str] = []

    if category_df.empty or "category" not in category_df.columns or "units_consumed" not in category_df.columns:
        warnings.append("No usable category-level consumption data found; using default weights.")
        weights = DEFAULT_CATEGORY_WEIGHTS.copy()
        summary = pd.DataFrame(
            [{"category": k, "units_consumed": v, "weight": v} for k, v in weights.items()]
        )
        return weights, summary, warnings

    df = category_df.copy()

    # Prefer real/provided files over sample/template data.
    if "is_sample" in df.columns and (~df["is_sample"]).any():
        df = df[~df["is_sample"]].copy()

    grouped = (
        df.groupby("category", dropna=True)["units_consumed"]
        .sum(min_count=1)
        .reset_index()
        .dropna(subset=["units_consumed"])
    )

    grouped = grouped[grouped["units_consumed"] > 0]

    if grouped.empty:
        warnings.append("Consumption values were empty/non-positive; using default weights.")
        weights = DEFAULT_CATEGORY_WEIGHTS.copy()
        summary = pd.DataFrame(
            [{"category": k, "units_consumed": v, "weight": v} for k, v in weights.items()]
        )
        return weights, summary, warnings

    total = grouped["units_consumed"].sum()
    grouped["weight"] = grouped["units_consumed"] / total

    weights = DEFAULT_CATEGORY_WEIGHTS.copy()
    for _, row in grouped.iterrows():
        weights[str(row["category"])] = float(row["weight"])

    # Normalize again in case some defaults were untouched and real categories were partial.
    total_weight = sum(weights.values())
    weights = {k: v / total_weight for k, v in weights.items()}

    summary = pd.DataFrame(
        [{"category": k, "weight": v} for k, v in sorted(weights.items(), key=lambda x: -x[1])]
    )

    return weights, summary, warnings


def category_multiplier_for_zone(zone_type: str, weights: dict[str, float]) -> float:
    category = ZONE_CATEGORY_MAP.get(zone_type, "others")
    default = DEFAULT_CATEGORY_WEIGHTS.get(category, 0.1)
    actual = weights.get(category, default)

    if default <= 0:
        return 1.0

    multiplier = actual / default
    return max(0.65, min(1.45, multiplier))


def calibration_note(mode: str, has_real_data: bool) -> str:
    if mode == "Demo Simulation":
        return "Demo mode uses built-in Malleshwaram-inspired synthetic assumptions only."

    if has_real_data and mode in {"Hybrid Calibrated", "Auto"}:
        return (
            "Hybrid mode uses public aggregate BESCOM-style category data to scale the "
            "Malleshwaram local simulation. It does not claim live feeder readings."
        )

    if has_real_data and mode == "Real Aggregate":
        return (
            "Real Aggregate mode shows the uploaded public category data directly. "
            "Local Malleshwaram estimates still require simulation unless exact feeder/DT files are provided."
        )

    return "No real public data files were detected, so NammaGrid is safely using demo simulation."
