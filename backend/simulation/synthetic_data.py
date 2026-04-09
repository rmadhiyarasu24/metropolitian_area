"""
Synthetic Data Sources
Simulates the three real-time data streams:
  1. Traffic Cameras  – vehicle counts, congestion levels per road segment
  2. Public Transit   – bus / train schedule, live delay estimates
  3. Ride-share API   – pickup / drop demand per zone, route density
"""
from __future__ import annotations
import random
import math
import time
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

# ── Peak-hour curve ──────────────────────────────────────────────────────────
def _peak_factor(sim_second: float, episode_length: float = 3600.0) -> float:
    """
    Returns a 0..1 multiplier that peaks at 25 % and 75 % of the episode
    (morning / evening rush respectively).
    """
    t = sim_second / episode_length
    am = math.exp(-0.5 * ((t - 0.25) / 0.07) ** 2)
    pm = math.exp(-0.5 * ((t - 0.75) / 0.07) ** 2)
    base = 0.25
    return min(1.0, base + 0.75 * max(am, pm))


# ── Camera Feed ──────────────────────────────────────────────────────────────
@dataclass
class CameraReading:
    edge_id: str
    vehicle_count: int           # Vehicles in the camera zone
    density: float               # Vehicles per km  (0 – 150)
    mean_speed_kmh: float        # Mean speed
    congestion_level: str        # FREE / MODERATE / CONGESTED / GRIDLOCK
    timestamp: float             # Simulation second


class TrafficCameraFeed:
    """
    Generates realistic synthetic camera readings for every road edge.
    """
    CONGESTION_THRESHOLDS = [
        (20,  "FREE"),
        (60,  "MODERATE"),
        (100, "CONGESTED"),
        (math.inf, "GRIDLOCK"),
    ]

    def __init__(self, edge_ids: List[str], seed: int = 42):
        self._edges = edge_ids
        self._rng   = random.Random(seed)
        self._noise = {e: 0.0 for e in edge_ids}

    def _congestion_label(self, density: float) -> str:
        for threshold, label in self.CONGESTION_THRESHOLDS:
            if density <= threshold:
                return label
        return "GRIDLOCK"

    def read(self, sim_second: float) -> List[CameraReading]:
        factor = _peak_factor(sim_second)
        readings: List[CameraReading] = []
        for edge in self._edges:
            # Smooth noise per edge
            self._noise[edge] = 0.7 * self._noise[edge] + 0.3 * self._rng.gauss(0, 0.15)
            density_raw = max(0.0, factor + self._noise[edge])
            density     = min(150.0, density_raw * 120)
            speed       = max(2.0, 80 * (1 - density / 150))
            count       = int(density * 0.4 + self._rng.randint(0, 3))
            readings.append(CameraReading(
                edge_id          = edge,
                vehicle_count    = count,
                density          = round(density, 2),
                mean_speed_kmh   = round(speed, 1),
                congestion_level = self._congestion_label(density),
                timestamp        = sim_second,
            ))
        return readings


# ── Transit Feed ─────────────────────────────────────────────────────────────
@dataclass
class TransitVehicle:
    vehicle_id: str
    route_id:   str
    line_type:  str        # "bus" | "metro"
    lat:        float
    lon:        float
    occupancy:  float      # 0..1
    delay_s:    float      # positive = late (seconds)
    next_stop:  str
    timestamp:  float


@dataclass
class BusRoute:
    route_id:  str
    stops:     List[str]
    schedule:  List[float]   # Planned arrival times (sim seconds)


class PublicTransitFeed:
    """
    Simulates a GTFS-Realtime-like feed for buses and metro lines.
    """
    def __init__(self, node_positions: Dict[str, Tuple[float, float]], seed: int = 7):
        self._rng  = random.Random(seed)
        self._nodes = node_positions
        self._node_list = list(node_positions.keys())
        self._routes = self._generate_routes()
        self._vehicles: Dict[str, dict] = {}
        self._initialize_vehicles()

    def _generate_routes(self) -> List[BusRoute]:
        routes = []
        n = len(self._node_list)
        for r in range(6):
            stops = self._rng.sample(self._node_list, k=min(6, n))
            schedule = [120 + r * 300 + i * 90 for i in range(len(stops))]
            routes.append(BusRoute(f"R{r+1:02d}", stops, schedule))
        return routes

    def _initialize_vehicles(self):
        for i, route in enumerate(self._routes):
            vid = f"bus_{i+1}"
            self._vehicles[vid] = {
                "route":     route,
                "stop_idx":  0,
                "delay":     0.0,
                "line_type": "metro" if i < 2 else "bus",
            }

    def read(self, sim_second: float) -> List[TransitVehicle]:
        factor = _peak_factor(sim_second)
        result = []
        for vid, vdata in self._vehicles.items():
            route     = vdata["route"]
            stop_idx  = vdata["stop_idx"]
            # Advance stop index
            if stop_idx < len(route.schedule) - 1:
                if sim_second >= route.schedule[stop_idx + 1] + vdata["delay"]:
                    vdata["stop_idx"] = stop_idx + 1
                    stop_idx = vdata["stop_idx"]
            # Random delay fluctuation based on congestion
            vdata["delay"] += self._rng.gauss(factor * 5, 2)
            vdata["delay"]  = max(0, min(vdata["delay"], 600))

            curr_stop = route.stops[min(stop_idx, len(route.stops) - 1)]
            lat, lon  = self._nodes.get(curr_stop, (13.08, 80.27))
            result.append(TransitVehicle(
                vehicle_id = vid,
                route_id   = route.route_id,
                line_type  = vdata["line_type"],
                lat        = lat + self._rng.gauss(0, 0.001),
                lon        = lon + self._rng.gauss(0, 0.001),
                occupancy  = min(1.0, 0.3 + factor * 0.6 + self._rng.gauss(0, 0.05)),
                delay_s    = round(vdata["delay"], 1),
                next_stop  = route.stops[min(stop_idx + 1, len(route.stops) - 1)],
                timestamp  = sim_second,
            ))
        return result


# ── Ride-share Feed ──────────────────────────────────────────────────────────
@dataclass
class RideShareZone:
    zone_id:       str
    lat:           float
    lon:           float
    pickup_demand: float   # Requests per minute
    drop_demand:   float
    active_rides:  int
    surge_factor:  float   # 1.0 = no surge


class RideShareFeed:
    """
    Simulates ride-share demand data (Uber / Lyft style).
    """
    def __init__(self, zone_positions: Dict[str, Tuple[float, float]], seed: int = 13):
        self._rng   = random.Random(seed)
        self._zones = zone_positions

    def read(self, sim_second: float) -> List[RideShareZone]:
        factor = _peak_factor(sim_second)
        result = []
        for zid, (lat, lon) in self._zones.items():
            pickup  = max(0, self._rng.gauss(factor * 8, 1.5))
            drop    = max(0, self._rng.gauss(factor * 7, 1.5))
            surge   = 1.0 + max(0.0, (factor - 0.5) * 3 + self._rng.gauss(0, 0.2))
            result.append(RideShareZone(
                zone_id       = zid,
                lat           = lat,
                lon           = lon,
                pickup_demand = round(pickup, 2),
                drop_demand   = round(drop, 2),
                active_rides  = int(self._rng.gauss(factor * 30, 5)),
                surge_factor  = round(surge, 2),
            ))
        return result
