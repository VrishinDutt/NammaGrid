from __future__ import annotations

import math
import pandas as pd
import plotly.express as px
import streamlit as st

from app.data_loader import load_raw_tables, summarize_tables, combine_category_tables
from app.calibration import (
    compute_category_weights,
    category_multiplier_for_zone,
    calibration_note,
    ZONE_CATEGORY_MAP,
)
from app.provenance import resolve_data_mode
from app.report_parser import extract_report_snippets
from app.tariff_model import estimate_cost, cost_proxy_note


st.set_page_config(
    page_title="NammaGrid",
    page_icon="⚡",
    layout="wide",
)


ZONE_PROFILES = {
    "8th Cross Residential Pocket": {
        "zone_type": "Residential",
        "base_kw": 220,
        "evening_lift": 1.75,
        "day_lift": 0.85,
        "night_lift": 0.55,
        "public_baseline": 12,
    },
    "Sampige Road Commercial Belt": {
        "zone_type": "Commercial",
        "base_kw": 310,
        "evening_lift": 1.45,
        "day_lift": 1.35,
        "night_lift": 0.35,
        "public_baseline": 18,
    },
    "15th Cross Mixed Zone": {
        "zone_type": "Mixed",
        "base_kw": 280,
        "evening_lift": 1.65,
        "day_lift": 1.1,
        "night_lift": 0.5,
        "public_baseline": 20,
    },
    "Margosa Road Public-Commercial Edge": {
        "zone_type": "Public-Commercial",
        "base_kw": 260,
        "evening_lift": 1.35,
        "day_lift": 1.25,
        "night_lift": 0.6,
        "public_baseline": 55,
    },
    "Temple Street Lighting Corridor": {
        "zone_type": "Street Lighting",
        "base_kw": 120,
        "evening_lift": 1.4,
        "day_lift": 0.15,
        "night_lift": 1.65,
        "public_baseline": 35,
    },
    "Malleshwaram Market Cluster": {
        "zone_type": "Market",
        "base_kw": 340,
        "evening_lift": 1.6,
        "day_lift": 1.45,
        "night_lift": 0.45,
        "public_baseline": 25,
    },
}


SCENARIO_PRESETS = {
    "Custom": {},
    "Evening residential peak": {
        "zone": "8th Cross Residential Pocket",
        "hour": 20,
        "season": "Summer",
        "consumers": 1800,
        "flexible": 28,
        "critical": 38,
        "transformer": 0.84,
        "objective": "Balanced",
    },
    "Commercial market load": {
        "zone": "Malleshwaram Market Cluster",
        "hour": 19,
        "season": "Festival / Event Day",
        "consumers": 2400,
        "flexible": 22,
        "critical": 32,
        "transformer": 0.88,
        "objective": "Reduce Peak Load",
    },
    "Streetlight night optimisation": {
        "zone": "Temple Street Lighting Corridor",
        "hour": 23,
        "season": "Winter",
        "consumers": 600,
        "flexible": 45,
        "critical": 60,
        "transformer": 0.62,
        "objective": "Reduce Carbon Proxy",
    },
    "High transformer stress": {
        "zone": "15th Cross Mixed Zone",
        "hour": 21,
        "season": "Summer",
        "consumers": 2600,
        "flexible": 18,
        "critical": 48,
        "transformer": 0.96,
        "objective": "Reduce Infrastructure Stress",
    },
    "Low-risk normal day": {
        "zone": "Margosa Road Public-Commercial Edge",
        "hour": 14,
        "season": "Monsoon",
        "consumers": 900,
        "flexible": 30,
        "critical": 32,
        "transformer": 0.52,
        "objective": "Balanced",
    },
}


SEASON_FACTOR = {
    "Summer": 1.18,
    "Monsoon": 0.98,
    "Winter": 0.92,
    "Festival / Event Day": 1.25,
}


OBJECTIVE_WEIGHTS = {
    "Balanced": {
        "peak": 0.30,
        "cost": 0.18,
        "infra": 0.24,
        "carbon": 0.16,
        "comfort": 0.08,
        "safety": 0.04,
    },
    "Reduce Peak Load": {
        "peak": 0.44,
        "cost": 0.14,
        "infra": 0.22,
        "carbon": 0.12,
        "comfort": 0.05,
        "safety": 0.03,
    },
    "Reduce Infrastructure Stress": {
        "peak": 0.22,
        "cost": 0.12,
        "infra": 0.42,
        "carbon": 0.12,
        "comfort": 0.07,
        "safety": 0.05,
    },
    "Reduce Cost": {
        "peak": 0.20,
        "cost": 0.42,
        "infra": 0.18,
        "carbon": 0.10,
        "comfort": 0.06,
        "safety": 0.04,
    },
    "Reduce Carbon Proxy": {
        "peak": 0.20,
        "cost": 0.12,
        "infra": 0.16,
        "carbon": 0.42,
        "comfort": 0.06,
        "safety": 0.04,
    },
}


ACTIONS = [
    {
        "action": "Shift flexible residential loads to off-peak windows",
        "category_fit": ["Residential", "Mixed"],
        "peak": 88,
        "cost": 72,
        "infra": 70,
        "carbon": 62,
        "comfort": 24,
        "safety": 8,
    },
    {
        "action": "Stagger commercial cooling and lighting loads",
        "category_fit": ["Commercial", "Mixed", "Market", "Public-Commercial"],
        "peak": 78,
        "cost": 66,
        "infra": 68,
        "carbon": 55,
        "comfort": 18,
        "safety": 7,
    },
    {
        "action": "Schedule pump or borewell loads away from evening peak",
        "category_fit": ["Public Infrastructure", "Public-Commercial", "Mixed"],
        "peak": 64,
        "cost": 58,
        "infra": 76,
        "carbon": 45,
        "comfort": 20,
        "safety": 12,
    },
    {
        "action": "Adaptive streetlight dimming after low-footfall hours",
        "category_fit": ["Street Lighting"],
        "peak": 52,
        "cost": 70,
        "infra": 50,
        "carbon": 74,
        "comfort": 10,
        "safety": 16,
    },
    {
        "action": "Transformer monitoring or maintenance priority",
        "category_fit": ["Residential", "Commercial", "Mixed", "Public-Commercial", "Market", "Street Lighting"],
        "peak": 50,
        "cost": 34,
        "infra": 92,
        "carbon": 30,
        "comfort": 8,
        "safety": 6,
    },
    {
        "action": "Rooftop solar or battery buffering recommendation",
        "category_fit": ["Residential", "Commercial", "Mixed", "Market"],
        "peak": 68,
        "cost": 62,
        "infra": 64,
        "carbon": 88,
        "comfort": 14,
        "safety": 7,
    },
    {
        "action": "No aggressive intervention required",
        "category_fit": ["Residential", "Commercial", "Mixed", "Public-Commercial", "Market", "Street Lighting"],
        "peak": 20,
        "cost": 12,
        "infra": 18,
        "carbon": 10,
        "comfort": 0,
        "safety": 0,
    },
]


def hour_factor(hour: int, profile: dict) -> float:
    if 18 <= hour <= 22:
        return profile["evening_lift"]
    if 9 <= hour <= 17:
        return profile["day_lift"]
    if hour >= 23 or hour <= 5:
        return profile["night_lift"]
    return 1.0


def estimate_load(
    zone: str,
    hour: int,
    season: str,
    consumers: int,
    category_weights: dict[str, float],
    active_mode: str,
) -> tuple[float, str, float]:
    profile = ZONE_PROFILES[zone]
    zone_type = profile["zone_type"]
    category = ZONE_CATEGORY_MAP.get(zone_type, "others")

    consumer_factor = max(0.45, min(2.0, consumers / 1500))
    calibration_multiplier = 1.0

    if active_mode == "Hybrid Calibrated":
        calibration_multiplier = category_multiplier_for_zone(zone_type, category_weights)

    load = (
        profile["base_kw"]
        * hour_factor(hour, profile)
        * SEASON_FACTOR[season]
        * consumer_factor
        * calibration_multiplier
        + profile["public_baseline"]
    )

    return round(load, 2), category, calibration_multiplier


def build_hourly_curve(zone: str, season: str, consumers: int, category_weights: dict[str, float], active_mode: str) -> pd.DataFrame:
    rows = []
    for hour in range(24):
        load, category, _ = estimate_load(zone, hour, season, consumers, category_weights, active_mode)
        flexible = load * 0.28
        critical = load * 0.38
        rows.append(
            {
                "hour": hour,
                "predicted_load_kw": load,
                "flexible_load_kw": round(flexible, 2),
                "critical_load_kw": round(critical, 2),
                "category": category,
            }
        )
    return pd.DataFrame(rows)


def risk_scores(
    hour: int,
    zone_type: str,
    season: str,
    flexible: int,
    critical: int,
    transformer: float,
) -> tuple[int, int, int, list[str]]:
    rules = []
    peak = 26

    if 18 <= hour <= 22:
        peak += 30
        rules.append("R1: Evening 18–22 peak window is active.")

    if zone_type in {"Commercial", "Mixed", "Market", "Public-Commercial"} and 17 <= hour <= 22:
        peak += 14
        rules.append("R2: Commercial/mixed evening activity increases clustered demand.")

    if zone_type == "Street Lighting" and (hour >= 19 or hour <= 5):
        peak += 12
        rules.append("R3: Night-heavy streetlight demand is active.")

    if transformer > 0.8:
        peak += 20
        rules.append("R4: Transformer load ratio is above the stress threshold.")

    if season in {"Summer", "Festival / Event Day"}:
        peak += 8
        rules.append("R5: Season/event factor increases demand pressure.")

    if flexible >= 30:
        peak -= 8
        rules.append("R6: Flexible load gives safe shifting opportunity.")

    if critical >= 50:
        peak += 10
        rules.append("R7: Critical load is high, so aggressive actions are penalised.")

    peak = int(max(0, min(100, peak)))

    infra = int(max(0, min(100, transformer * 72 + (critical * 0.22) + (18 if 18 <= hour <= 22 else 0))))
    comfort = int(max(0, min(100, 18 + critical * 0.5 - flexible * 0.25)))

    if peak < 40:
        rules.append("R8: Low-risk scenario; no aggressive intervention may be preferred.")

    return peak, infra, comfort, rules


def rank_actions(zone_type: str, objective: str, peak_risk: int, infra: int, comfort: int, critical: int) -> pd.DataFrame:
    weights = OBJECTIVE_WEIGHTS[objective]
    rows = []

    for item in ACTIONS:
        fit_bonus = 12 if zone_type in item["category_fit"] else -8
        stress_bonus = (peak_risk + infra) / 12

        safety_penalty = item["safety"]
        comfort_penalty = item["comfort"]

        if critical >= 50 and item["action"] != "No aggressive intervention required":
            safety_penalty += 8
            comfort_penalty += 5

        if peak_risk < 40 and item["action"] == "No aggressive intervention required":
            fit_bonus += 24

        utility = (
            item["peak"] * weights["peak"]
            + item["cost"] * weights["cost"]
            + item["infra"] * weights["infra"]
            + item["carbon"] * weights["carbon"]
            + fit_bonus
            + stress_bonus
            - comfort_penalty * weights["comfort"]
            - safety_penalty * weights["safety"]
        )

        rows.append(
            {
                "action": item["action"],
                "utility_score": round(utility, 2),
                "peak_reduction": item["peak"],
                "cost_saving": item["cost"],
                "infrastructure_relief": item["infra"],
                "carbon_proxy": item["carbon"],
                "comfort_penalty": comfort_penalty,
                "safety_penalty": safety_penalty,
            }
        )

    return pd.DataFrame(rows).sort_values("utility_score", ascending=False).reset_index(drop=True)


def build_zone_table(category_weights: dict[str, float], active_mode: str) -> pd.DataFrame:
    rows = []
    for zone, profile in ZONE_PROFILES.items():
        load, category, mult = estimate_load(zone, 19, "Summer", 1500, category_weights, active_mode)
        rows.append(
            {
                "zone": zone,
                "zone_type": profile["zone_type"],
                "category_proxy": category,
                "calibration_multiplier": round(mult, 3),
                "summer_evening_load_kw": load,
                "public_baseline_kw": profile["public_baseline"],
            }
        )
    return pd.DataFrame(rows)


@st.cache_data(show_spinner=False)
def cached_bundle():
    return load_raw_tables()


@st.cache_data(show_spinner=False)
def cached_report_snippets():
    return extract_report_snippets()


st.title("⚡ NammaGrid")
st.subheader("A Hyperlocal AI Energy Optimisation Agent for Malleshwaram")
st.caption("Motto: Optimize, don’t cut off.")

bundle = cached_bundle()
category_df = combine_category_tables(bundle)
category_weights, category_summary, calibration_warnings = compute_category_weights(category_df)

with st.sidebar:
    st.header("Scenario Controls")

    requested_mode = st.selectbox(
        "Data mode",
        ["Auto", "Demo Simulation", "Real Aggregate", "Hybrid Calibrated"],
        index=0,
    )

    provenance = resolve_data_mode(requested_mode, bundle)

    preset = st.selectbox("Demo preset", list(SCENARIO_PRESETS.keys()), index=1)
    defaults = SCENARIO_PRESETS[preset]

    zone = st.selectbox(
        "Malleshwaram zone",
        list(ZONE_PROFILES.keys()),
        index=list(ZONE_PROFILES.keys()).index(defaults.get("zone", "8th Cross Residential Pocket")),
    )
    profile = ZONE_PROFILES[zone]

    hour = st.slider("Hour of day", 0, 23, int(defaults.get("hour", 20)))
    season = st.selectbox(
        "Season",
        list(SEASON_FACTOR.keys()),
        index=list(SEASON_FACTOR.keys()).index(defaults.get("season", "Summer")),
    )
    consumers = st.slider("Estimated consumers", 100, 5000, int(defaults.get("consumers", 1800)), step=100)
    flexible = st.slider("Flexible load %", 0, 70, int(defaults.get("flexible", 28)))
    critical = st.slider("Critical load %", 0, 90, int(defaults.get("critical", 38)))
    transformer = st.slider("Transformer load ratio", 0.10, 1.20, float(defaults.get("transformer", 0.84)), step=0.01)
    objective = st.selectbox(
        "Optimisation objective",
        list(OBJECTIVE_WEIGHTS.keys()),
        index=list(OBJECTIVE_WEIGHTS.keys()).index(defaults.get("objective", "Balanced")),
    )

active_mode = provenance.active_mode
if active_mode == "Real Aggregate":
    active_mode_for_sim = "Demo Simulation"
else:
    active_mode_for_sim = active_mode

predicted_load, category, calibration_multiplier = estimate_load(
    zone, hour, season, consumers, category_weights, active_mode_for_sim
)

peak_risk, infra_stress, comfort_disruption, rules = risk_scores(
    hour, profile["zone_type"], season, flexible, critical, transformer
)

ranked = rank_actions(profile["zone_type"], objective, peak_risk, infra_stress, comfort_disruption, critical)
winner = ranked.iloc[0]
hourly = build_hourly_curve(zone, season, consumers, category_weights, active_mode_for_sim)
zone_table = build_zone_table(category_weights, active_mode_for_sim)

tabs = st.tabs(
    [
        "Dashboard",
        "Real Data Grounding",
        "Report Evidence",
        "Methodology",
        "Viva Guide",
    ]
)

with tabs[0]:
    st.markdown(f"**Data Mode:** `{provenance.badge}`")
    st.markdown(calibration_note(active_mode, provenance.is_real_grounded))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Predicted Load", f"{predicted_load:.1f} kW")
    m2.metric("Peak Risk", f"{peak_risk}/100")
    m3.metric("Infrastructure Stress", f"{infra_stress}/100")
    m4.metric("Comfort Disruption", f"{comfort_disruption}/100")

    st.divider()

    st.subheader("Agent Recommendation")
    st.success(f"Selected action: **{winner['action']}**")
    st.write(
        f"This action won with utility score **{winner['utility_score']}** under the "
        f"**{objective}** objective. The agent considered peak reduction, cost saving, "
        "infrastructure relief, carbon proxy reduction, comfort penalty, and safety penalty."
    )
    st.info("Safety guardrail: NammaGrid never recommends full power cutoffs, blackouts, or unsafe load shedding.")

    c1, c2 = st.columns(2)

    with c1:
        st.subheader("Hourly Demand Curve")
        fig = px.line(
            hourly,
            x="hour",
            y=["predicted_load_kw", "flexible_load_kw", "critical_load_kw"],
            markers=True,
            title=f"24-hour load profile: {zone}",
        )
        st.plotly_chart(fig, width="stretch")

    with c2:
        st.subheader("Utility Score Ranking")
        fig2 = px.bar(
            ranked,
            x="utility_score",
            y="action",
            orientation="h",
            title="Candidate action utility comparison",
        )
        fig2.update_layout(yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig2, width="stretch")

    st.subheader("Rules Fired")
    for rule in rules:
        st.write(f"- {rule}")

    st.subheader("Utility Score Breakdown")
    st.dataframe(ranked, width="stretch")

    st.subheader("Malleshwaram Zone Table")
    st.dataframe(zone_table, width="stretch")

    st.subheader("Approximate Cost Proxy")
    cost = estimate_cost(predicted_load, category)
    st.write(f"Estimated hourly cost proxy for `{category}`: **₹{cost:,.0f}**")
    st.caption(cost_proxy_note())

with tabs[1]:
    st.header("Real Data Grounding & Assumptions")

    st.subheader("Loaded Data Files")
    summary = summarize_tables(bundle)
    if summary.empty:
        st.warning("No CSV/XLSX files were loaded from data/raw/. Demo Simulation Mode remains available.")
    else:
        st.dataframe(summary, width="stretch")

    st.subheader("Detected Category Data")
    if category_df.empty:
        st.warning("No usable category-level table could be combined.")
    else:
        st.dataframe(category_df.head(100), width="stretch")

    st.subheader("Calibration Weights")
    st.dataframe(category_summary, width="stretch")

    if not category_summary.empty:
        fig = px.pie(category_summary, names="category", values="weight", title="Category weight calibration")
        st.plotly_chart(fig, width="stretch")

    st.subheader("Assumptions")
    for item in provenance.assumptions:
        st.write(f"- {item}")

    all_warnings = provenance.warnings + calibration_warnings
    if all_warnings:
        st.subheader("Warnings")
        for warning in all_warnings:
            st.warning(warning)

with tabs[2]:
    st.header("Evidence from Reports")
    snippets = cached_report_snippets()

    if snippets.empty:
        st.info("No PDF report snippets found yet. Add BESCOM audit/tariff PDFs to data/raw/ and rerun.")
    else:
        st.dataframe(snippets, width="stretch")
        for _, row in snippets.head(12).iterrows():
            with st.expander(f"{row['source_file']} | page {row['page']} | {row['keyword']}"):
                st.write(row["snippet"])

with tabs[3]:
    st.header("Methodology and Techniques Used")
    st.markdown(
        """
### What NammaGrid solves
NammaGrid models local electricity demand pressure in Malleshwaram and recommends safe optimisation actions.

### What is real vs simulated
- **Real:** uploaded public BESCOM-style aggregate consumption tables and PDF report snippets.
- **Simulated:** Malleshwaram block-level demand, because live feeder/transformer/household data is not publicly provided here.
- **Hybrid:** real aggregate category weights calibrate the local simulation.

### AI techniques used
- Rule-based expert system for interpretable conditions.
- Utility-based agent for action ranking.
- Demand estimation and 24-hour scenario simulation.
- Constraint handling to avoid power cutoff recommendations.
- Explainability through fired rules, score tables, and provenance.

### Why this is valid for Intro to AI
The project demonstrates PEAS formulation, agent reasoning, rule firing, utility maximisation, explainability, and safe decision constraints in a real urban-energy context.
        """
    )

with tabs[4]:
    st.header("Viva Guide")
    st.markdown(
        """
### 2-minute explanation
NammaGrid is a hyperlocal AI energy optimisation agent for Malleshwaram. It estimates local demand, detects peak-risk conditions, ranks safe interventions, and explains the selected action. The motto is **Optimize, don’t cut off**, so the system avoids unsafe recommendations like shutdowns or blackouts.

### PEAS
- **Performance:** reduce peak stress, cost proxy, infrastructure strain, carbon proxy, and disruption.
- **Environment:** Malleshwaram zones, public aggregate data, demand patterns, transformer stress proxy.
- **Actuators:** recommendations such as load shifting, staggering, dimming, monitoring, and buffering.
- **Sensors:** user inputs, public data files, PDF report snippets, synthetic demand profiles.

### Why not a generic electricity saver?
Because it is local, scenario-based, explainable, and utility-driven. It does not simply say “use less electricity”; it ranks safe actions based on local constraints.

### Limitations
The app is not connected to live BESCOM operations. It is a decision-support simulation calibrated with public aggregate data when available.
        """
    )
