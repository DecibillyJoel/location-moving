"""Walk graph and walkshed measurement on OpenStreetMap data."""
from __future__ import annotations

import heapq
import math

from tool.geo import haversine_km

WALK_HIGHWAYS = frozenset(
    {
        "footway",
        "path",
        "pedestrian",
        "steps",
        "living_street",
        "residential",
        "service",
        "unclassified",
        "tertiary",
        "secondary",
        "primary",
        "track",
        "cycleway",
    }
)
SNAP_LIMIT_M = 150.0
REACH_M = 1600.0
GRID_DEG = 0.002
CELL_M = GRID_DEG * 111_195.0
ESSENTIAL_AMENITIES = frozenset(
    {"bank", "post_office", "library", "clinic", "doctors", "laundry", "dry_cleaning"}
)
FOOD_DRINK_AMENITIES = frozenset({"restaurant", "fast_food", "ice_cream", "food_court"})
NIGHTLIFE_AMENITIES = frozenset({"bar", "pub", "nightclub"})
SOCIAL_AMENITIES = frozenset(
    {"community_centre", "conference_centre", "events_venue", "social_centre", "exhibition_centre"}
)
GROCERY_SHOPS = frozenset(
    {"supermarket", "grocery", "greengrocer", "convenience", "butcher", "bakery", "deli", "farm"}
)
ENTERTAINMENT_AMENITIES = frozenset({"cinema", "theatre", "arts_centre"})
MUSIC_SHOPS = frozenset({"music", "musical_instrument"})
MUSIC_AMENITIES = frozenset({"music_school", "music_venue"})
GAMING_SHOPS = frozenset({"video_games", "games"})
GAMING_LEISURE = frozenset({"amusement_arcade", "escape_game"})
TECH_SHOPS = frozenset({"electronics", "computer"})
NERD_SHOPS = frozenset({"books", "comics", "anime", "hobby", "model", "art"})
CATEGORY_TOKENS = (
    "coffee",
    "food_drink",
    "shops",
    "fitness",
    "parks",
    "entertainment",
    "nightlife",
    "social",
    "music",
    "gaming",
    "tech",
    "nerd",
)


def classify(tags: dict[str, str]) -> set[str]:
    """Map OSM tags to one token. The first match wins."""
    amenity = tags.get("amenity")
    shop = tags.get("shop")
    leisure = tags.get("leisure")
    if amenity == "cafe" or shop == "coffee" or "coffee_shop" in tags.get("cuisine", ""):
        return {"coffee"}
    if amenity in FOOD_DRINK_AMENITIES:
        return {"food_drink"}
    if amenity in NIGHTLIFE_AMENITIES:
        return {"nightlife"}
    if amenity in SOCIAL_AMENITIES or leisure == "community_centre":
        return {"social"}
    if shop in GROCERY_SHOPS:
        return {"grocery"}
    if amenity == "pharmacy" or tags.get("healthcare") == "pharmacy":
        return {"pharmacy"}
    if amenity in ESSENTIAL_AMENITIES:
        return {f"essential:{amenity}"}
    if shop == "hardware":
        return {"essential:hardware"}
    if leisure in {"fitness_centre", "sports_centre"} or tags.get("sport") == "fitness":
        return {"fitness"}
    if leisure in {"park", "garden", "nature_reserve"}:
        return {"parks"}
    if amenity in ENTERTAINMENT_AMENITIES or tags.get("tourism") == "museum":
        return {"entertainment"}
    if shop in MUSIC_SHOPS or amenity in MUSIC_AMENITIES:
        return {"music"}
    if shop in GAMING_SHOPS or leisure in GAMING_LEISURE:
        return {"gaming"}
    if (
        shop in TECH_SHOPS
        or tags.get("craft") == "electronics_repair"
        or tags.get("office") == "coworking"
        or amenity == "coworking_space"
    ):
        return {"tech"}
    if shop in NERD_SHOPS or amenity == "public_bookcase":
        return {"nerd"}
    if (
        tags.get("highway") == "bus_stop"
        or tags.get("railway") in {"station", "tram_stop"}
        or amenity == "ferry_terminal"
    ):
        return {"transit"}
    if shop:
        return {"shops"}
    return set()


def is_walkable(tags: dict[str, str]) -> bool:
    return tags.get("highway") in WALK_HIGHWAYS and tags.get("foot") != "no"


class Graph:
    """Undirected walk graph with a grid index for nearest-node lookup."""

    def __init__(self, adj: dict[int, list[tuple[int, float]]], coords: dict[int, tuple[float, float]]):
        self.adj = adj
        self.coords = coords
        self._grid: dict[tuple[int, int], list[int]] = {}
        for node_id, (lat, lon) in coords.items():
            self._grid.setdefault(self._cell(lat, lon), []).append(node_id)

    @staticmethod
    def _cell(lat: float, lon: float) -> tuple[int, int]:
        return (math.floor(lat / GRID_DEG), math.floor(lon / GRID_DEG))

    def nearest(self, lat: float, lon: float, limit_m: float = SNAP_LIMIT_M) -> tuple[int, float] | None:
        best: tuple[int, float] | None = None
        center_lat, center_lon = self._cell(lat, lon)
        max_ring = int(limit_m / CELL_M) + 1
        cos_lat = max(0.01, math.cos(math.radians(lat)))
        lon_ring = int(max_ring / cos_lat) + 1
        for d_lat in range(-max_ring, max_ring + 1):
            for d_lon in range(-lon_ring, lon_ring + 1):
                cell = (center_lat + d_lat, center_lon + d_lon)
                for node_id in self._grid.get(cell, ()):
                    node_lat, node_lon = self.coords[node_id]
                    meters = haversine_km(lat, lon, node_lat, node_lon) * 1000
                    if meters <= limit_m and (best is None or meters < best[1]):
                        best = (node_id, meters)
        return best


def build_graph(ways: list[dict]) -> Graph:
    adj: dict[int, list[tuple[int, float]]] = {}
    coords: dict[int, tuple[float, float]] = {}
    for way in ways:
        nodes = way["nodes"]
        way_coords = way["coords"]
        for node_id, point in zip(nodes, way_coords):
            coords.setdefault(node_id, point)
        for i in range(len(nodes) - 1):
            first, second = nodes[i], nodes[i + 1]
            if first == second:
                continue
            (lat1, lon1), (lat2, lon2) = way_coords[i], way_coords[i + 1]
            meters = haversine_km(lat1, lon1, lat2, lon2) * 1000
            adj.setdefault(first, []).append((second, meters))
            adj.setdefault(second, []).append((first, meters))
    return Graph(adj, coords)


class Walkshed:
    """Measure points of interest reachable from a place centroid along the walk graph."""

    def __init__(self, graph: Graph, pois: list[dict]):
        self.graph = graph
        self._tokens = [poi["tokens"] for poi in pois]
        self._by_node: dict[int, list[int]] = {}
        for index, poi in enumerate(pois):
            way_nodes = poi.get("way_nodes")
            if way_nodes is not None:
                attached = [node for node in way_nodes if node in graph.coords]
                if not attached and poi.get("lat") is not None and poi.get("lon") is not None:
                    near = graph.nearest(poi["lat"], poi["lon"])
                    attached = [near[0]] if near is not None else []
            else:
                near = graph.nearest(poi["lat"], poi["lon"])
                attached = [near[0]] if near is not None else []
            for node in dict.fromkeys(attached):
                self._by_node.setdefault(node, []).append(index)

    def measure(self, lat: float, lon: float, reach_m: float = REACH_M) -> dict | None:
        start = self.graph.nearest(lat, lon)
        if start is None:
            return None
        dist = {start[0]: 0.0}
        heap = [(0.0, start[0])]
        while heap:
            meters_so_far, node = heapq.heappop(heap)
            if meters_so_far > dist.get(node, math.inf):
                continue
            for neighbor, meters in self.graph.adj.get(node, ()):
                total = meters_so_far + meters
                if total <= reach_m and total < dist.get(neighbor, math.inf):
                    dist[neighbor] = total
                    heapq.heappush(heap, (total, neighbor))

        poi_dist: dict[int, float] = {}
        for node, meters in dist.items():
            for index in self._by_node.get(node, ()):
                if index not in poi_dist or meters < poi_dist[index]:
                    poi_dist[index] = meters

        counts = {token: 0 for token in CATEGORY_TOKENS}
        essentials: set[str] = set()
        walk: dict[str, float | None] = {"grocery": None, "pharmacy": None, "transit": None}
        for index, meters in poi_dist.items():
            for token in self._tokens[index]:
                if token in counts:
                    counts[token] += 1
                elif token.startswith("essential:"):
                    essentials.add(token)
                elif token in walk:
                    if walk[token] is None or meters < walk[token]:
                        walk[token] = meters
        return {
            **counts,
            "essentials": len(essentials),
            "grocery_walk_m": walk["grocery"],
            "pharmacy_walk_m": walk["pharmacy"],
            "transit_walk_m": walk["transit"],
        }
