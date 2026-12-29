"""Zillow 1-bedroom asking rents through the Apify actor."""
from __future__ import annotations

import math
import re

import requests

from tool import net

ACTOR_URL = "https://api.apify.com/v2/acts/igolaizola~zillow-scraper-ppe/run-sync-get-dataset-items"
COST_PER_RESULT = 0.0009
MAX_ITEMS = 8
LEGAL_SUFFIXES = {"city", "town", "borough", "township", "village", "municipality", "cdp"}


def search_name(place_name: str, state: str) -> str:
    """Turn a Census place name into a city search string such as 'Dormont, PA'."""
    short = place_name.split(",")[0].strip()
    short = re.sub(r"\s*\([^)]*\)$", "", short).strip()
    parts = short.rsplit(" ", 1)
    if len(parts) == 2 and parts[1].lower() in LEGAL_SUFFIXES:
        short = parts[0]
    return f"{short}, {state}"


def actor_input(place_name: str, state: str, max_items: int = MAX_ITEMS) -> dict:
    return {
        "operation": "rent",
        "sortBy": "bedrooms",
        "minBeds": 1,
        "maxBeds": 1,
        "minBaths": 1,
        "space": "entirePlace",
        "minPrice": 500,
        "apartmentCommunity": False,
        "locations": [search_name(place_name, state)],
        "locationType": "city",
        "maxItems": max_items,
        "flattenOutput": True,
    }


def pick_prices(items: list[dict]) -> list[dict]:
    """Keep priced 1-bedroom property listings, sorted by price low to high."""
    rows = []
    for item in items or []:
        if item.get("_type") != "property":
            continue
        if item.get("bedrooms") != 1:
            continue
        price = item.get("price")
        if isinstance(price, dict):
            price = price.get("value")
        if price is None:
            price = item.get("price.value")
        if isinstance(price, bool) or not isinstance(price, (int, float)):
            continue
        value = float(price)
        if not math.isfinite(value) or value <= 0:
            continue
        rows.append({"price": value, "url": net.clean_url(item.get("url"))})
    rows.sort(key=lambda row: row["price"])
    return rows


def row_for(geoid: str, items: list[dict], fetched_at: str) -> dict:
    prices = pick_prices(items)
    kept = prices[:2]
    rent = sum(row["price"] for row in kept) / len(kept) if kept else None
    return {
        "geoid": geoid,
        "rent_1br": rent,
        "low_1br": kept[0]["price"] if kept else None,
        "high_1br": kept[1]["price"] if len(kept) > 1 else None,
        "listings_1br": len(prices),
        "url": kept[0]["url"] if kept else None,
        "fetched_at": fetched_at,
    }


def fetch_place_rentals(place_name: str, state: str, key: str, http=None, timeout: int = 200) -> list[dict]:
    if http is None:
        http = requests.post
    response = net.request_with_retry(
        ACTOR_URL,
        http=http,
        kwargs={
            "json": actor_input(place_name, state),
            "headers": {"Authorization": f"Bearer {key}"},
            "params": {"timeout": 180},
            "timeout": timeout,
        },
        attempts=1,
        label="Apify request",
        secrets=(key,),
    )
    try:
        items = response.json()
    except ValueError:
        raise RuntimeError("Apify response was not JSON") from None
    if not isinstance(items, list):
        raise RuntimeError("Apify response was not a list")
    return items
