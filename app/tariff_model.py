from __future__ import annotations


DEFAULT_TARIFF_PER_KWH = {
    "domestic": 6.5,
    "commercial": 8.5,
    "street_light": 7.0,
    "public_water_works": 7.2,
    "public": 7.2,
    "industry": 8.0,
    "others": 7.5,
}


def tariff_for_category(category: str) -> float:
    return DEFAULT_TARIFF_PER_KWH.get(category, DEFAULT_TARIFF_PER_KWH["others"])


def estimate_cost(load_kwh: float, category: str = "others") -> float:
    return float(load_kwh) * tariff_for_category(category)


def cost_proxy_note() -> str:
    return (
        "Cost is an approximate tariff proxy. Exact BESCOM/KERC slab and TOD tariff parsing "
        "can be added when structured tariff tables are provided."
    )
