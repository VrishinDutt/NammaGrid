from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.data_loader import DataBundle


DataMode = Literal["Auto", "Demo Simulation", "Real Aggregate", "Hybrid Calibrated"]


@dataclass
class ProvenanceState:
    requested_mode: str
    active_mode: str
    badge: str
    is_real_grounded: bool
    assumptions: list[str]
    warnings: list[str]


def resolve_data_mode(requested_mode: str, bundle: DataBundle) -> ProvenanceState:
    has_real = bundle.has_real_tables
    has_any = bundle.has_any_tables

    warnings = list(bundle.warnings)

    if requested_mode == "Demo Simulation":
        active = "Demo Simulation"
    elif requested_mode == "Real Aggregate":
        active = "Real Aggregate" if has_any else "Demo Simulation"
        if not has_any:
            warnings.append("Real Aggregate mode requested, but no tabular files were available.")
    elif requested_mode == "Hybrid Calibrated":
        active = "Hybrid Calibrated" if has_any else "Demo Simulation"
        if not has_any:
            warnings.append("Hybrid mode requested, but no tabular files were available.")
    else:
        active = "Hybrid Calibrated" if has_any else "Demo Simulation"

    assumptions = [
        "NammaGrid does not use live BESCOM feeder, transformer, or household smart-meter data.",
        "Uploaded public aggregate data is used for calibration/context, not direct grid control.",
        "Malleshwaram block-level estimates remain a local simulation unless exact local feeder/DT data is provided.",
        "Recommendations are planning suggestions, not operational switching instructions.",
    ]

    badge = active
    if active == "Hybrid Calibrated" and not has_real:
        badge += " using sample/template data"

    return ProvenanceState(
        requested_mode=requested_mode,
        active_mode=active,
        badge=badge,
        is_real_grounded=has_real,
        assumptions=assumptions,
        warnings=warnings,
    )
