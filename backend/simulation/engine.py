"""
Urban Simulation Engine
-----------------------
Provides TWO operating modes (controlled by config.USE_SUMO):
  • SUMO mode   – connects via TraCI to a running SUMO process
  • Pure-Python  – fast, dependency-free discrete-event simulation
    on a networkx grid graph (used when SUMO is not installed)

Both modes expose the same interface so the RL environment and the
API layer don't care which backend is active.
"""
from __future__ import annotations
import math
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import networkx as nx
import numpy as np

from config import (
    GRID_ROWS, GRID_COLS, BLOCK_LENGTH_M,
    MIN_GREEN_TIME, MAX_GREEN_TIME, DEFAULT_GREEN, DEFAULT_YELLOW,
    SIM_STEP_SECONDS, MAX_SIM_STEPS,
    EMISSION_IDLE_G_S, EMISSION_MOVING_G_S,
    USE_SUMO, SUMO_BINARY, SUMO_CONFIG_FILE,
)
from simulation.synthetic_data import (
    TrafficCameraFeed, PublicTransitFeed, RideShareFeed,
    CameraReading, TransitVehicle, RideShareZone,
)


# ─────────────────────────────────────────────────────────────────────────────
# Data Structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SignalPhase:
    green_edge:  str        # Which approach gets green
    green_time:  float      # Duration in sim seconds
    elapsed:     float = 0.0
    yellow:      bool  = False


@dataclass
class Intersection:
    node_id:       str
    lat:           float
    lon:           float
    phase_idx:     int   = 0
    phase_elapsed: float = 0.0
    green_times:   List[float] = field(default_factory=list)  # per approach
    approaches:    List[str]   = field(default_factory=list)  # edge ids arriving
    is_emergency:  bool        = False

    @property
    def current_phase(self) -> str:
        return self.approaches[self.phase_idx] if self.approaches else ""

    def current_green_time(self) -> float:
        if not self.green_times:
            return DEFAULT_GREEN
        return self.green_times[self.phase_idx]


@dataclass
class VehicleState:
    vid:         str
    edge_id:     str
    position:    float    # metres along edge
    speed:       float    # m/s
    waiting:     float    # seconds waiting (at red)
    emissions:   float    # g CO₂ accumulated


@dataclass
class SimSnapshot:
    """Complete state snapshot pushed to the API and RL environment."""
    step:           int
    sim_second:     float
    vehicles:       List[VehicleState]
    intersections:  List[Intersection]
    camera_data:    List[CameraReading]
    transit_data:   List[TransitVehicle]
    rideshare_data: List[RideShareZone]
    avg_wait:       float        # seconds
    total_emissions: float       # g CO₂ this step
    throughput:     int          # vehicles that crossed an intersection
    episode_done:   bool


# ─────────────────────────────────────────────────────────────────────────────
# Pure-Python Simulation Engine
# ─────────────────────────────────────────────────────────────────────────────

class PythonSimEngine:
    """
    Lightweight discrete-event traffic simulation on a regular grid.
    Each edge has a queue of vehicles; signals control flow.
    """

    # Idiomatic constants
    MAX_EDGE_DENSITY = 30     # vehicles per edge
    VEHICLE_SPEED_MS = 13.9  # ~50 km/h free-flow
    ARRIVAL_RATE     = 0.8   # vehicles injected per step (Poisson λ)

    def __init__(self, seed: int = 0):
        self._rng  = random.Random(seed)
        self._np_rng = np.random.default_rng(seed)
        self.step      = 0
        self.sim_time  = 0.0
        self.done      = False

        # Build road network as a grid
        self._graph, self._nodes, self._edges = self._build_grid()

        # Intersections (every grid node)
        self.intersections: Dict[str, Intersection] = {}
        for nid, (lat, lon) in self._nodes.items():
            approaches = [
                eid for eid in self._edges
                if self._edges[eid]["to"] == nid
            ]
            green_times = [DEFAULT_GREEN] * len(approaches)
            self.intersections[nid] = Intersection(
                node_id    = nid,
                lat        = lat,
                lon        = lon,
                approaches = approaches,
                green_times= green_times,
            )

        # Vehicle queues per edge  (edge_id → list of VehicleState)
        self._queues: Dict[str, List[VehicleState]] = {e: [] for e in self._edges}
        self._vid_counter = 0
        self._throughput  = 0

        # Synthetic data feeds
        self._cameras   = TrafficCameraFeed(list(self._edges.keys()))
        self._transit   = PublicTransitFeed(self._nodes)
        self._rideshare = RideShareFeed(
            {nid: pos for nid, pos in list(self._nodes.items())[::3]}  # every 3rd node = zone
        )

        # Cumulative metrics
        self._cum_emissions = 0.0

    # ── Grid construction ────────────────────────────────────────────────────

    def _build_grid(self):
        G = nx.grid_2d_graph(GRID_ROWS, GRID_COLS)
        G = G.to_directed()

        # Node positions (lat/lon centred on Chennai-ish coordinates)
        lat0, lon0 = 13.08, 80.27
        step_lat   = BLOCK_LENGTH_M / 111_000   # degrees
        step_lon   = BLOCK_LENGTH_M / (111_000 * math.cos(math.radians(lat0)))

        nodes: Dict[str, Tuple[float, float]] = {}
        for r, c in G.nodes():
            nid = f"N{r}{c}"
            lat = lat0 + r * step_lat
            lon = lon0 + c * step_lon
            nodes[nid] = (lat, lon)

        edges: Dict[str, dict] = {}
        for (r1, c1), (r2, c2) in G.edges():
            fr = f"N{r1}{c1}"
            to = f"N{r2}{c2}"
            eid = f"{fr}_{to}"
            edges[eid] = {
                "from":   fr,
                "to":     to,
                "length": BLOCK_LENGTH_M,
            }

        return G, nodes, edges

    # ── Public interface ─────────────────────────────────────────────────────

    def reset(self) -> SimSnapshot:
        self.step     = 0
        self.sim_time = 0.0
        self.done     = False
        self._throughput       = 0
        self._cum_emissions    = 0.0
        self._queues           = {e: [] for e in self._edges}
        self._vid_counter      = 0
        for inx in self.intersections.values():
            inx.phase_idx     = 0
            inx.phase_elapsed = 0.0
            inx.green_times   = [DEFAULT_GREEN] * len(inx.approaches)
        return self._snapshot()

    def step_sim(self, actions: Optional[Dict[str, List[float]]] = None) -> SimSnapshot:
        """
        Advance simulation by one tick (SIM_STEP_SECONDS).
        actions: {intersection_id: [green_time_approach_0, green_time_approach_1, ...]}
        """
        if self.done:
            return self._snapshot()

        self._throughput = 0

        # Apply RL actions (adjusted green times)
        if actions:
            for nid, green_list in actions.items():
                if nid in self.intersections:
                    inx = self.intersections[nid]
                    for i, gt in enumerate(green_list):
                        if i < len(inx.green_times):
                            inx.green_times[i] = float(
                                np.clip(gt, MIN_GREEN_TIME, MAX_GREEN_TIME)
                            )

        # Inject new vehicles (Poisson arrivals on boundary edges)
        boundary_edges = [
            eid for eid, edata in self._edges.items()
            if edata["from"].startswith("N0") or edata["from"].endswith("0")
        ]
        for eid in boundary_edges:
            if self._rng.random() < self.ARRIVAL_RATE * SIM_STEP_SECONDS / 10:
                self._vid_counter += 1
                self._queues[eid].append(VehicleState(
                    vid       = f"v{self._vid_counter}",
                    edge_id   = eid,
                    position  = 0.0,
                    speed     = self.VEHICLE_SPEED_MS,
                    waiting   = 0.0,
                    emissions = 0.0,
                ))

        # Update signals
        for inx in self.intersections.values():
            inx.phase_elapsed += SIM_STEP_SECONDS
            if inx.phase_elapsed >= inx.current_green_time() + DEFAULT_YELLOW:
                inx.phase_idx     = (inx.phase_idx + 1) % max(1, len(inx.approaches))
                inx.phase_elapsed = 0.0

        # Move vehicles
        step_emissions = 0.0
        for eid, queue in self._queues.items():
            edge       = self._edges[eid]
            dst_node   = edge["to"]
            inx        = self.intersections.get(dst_node)
            signal_green = (inx is None) or (inx.current_phase == eid)

            to_advance: List[VehicleState] = []
            still_waiting: List[VehicleState] = []

            for v in queue:
                if v.position >= edge["length"]:
                    to_advance.append(v)
                    continue

                if signal_green or v.position < edge["length"] - 20:
                    # Vehicle moves
                    v.position += self.VEHICLE_SPEED_MS * SIM_STEP_SECONDS
                    v.speed     = self.VEHICLE_SPEED_MS
                    emit        = EMISSION_MOVING_G_S * SIM_STEP_SECONDS
                else:
                    # Vehicle waits at red
                    v.waiting  += SIM_STEP_SECONDS
                    v.speed     = 0.0
                    emit        = EMISSION_IDLE_G_S * SIM_STEP_SECONDS

                v.emissions   += emit
                step_emissions += emit
                still_waiting.append(v)

            # Move advanced vehicles to downstream edge
            for v in to_advance:
                self._throughput += 1
                out_edges = [
                    eid2 for eid2, edata in self._edges.items()
                    if edata["from"] == dst_node
                ]
                if out_edges and len(self._queues[out_edges[0]]) < self.MAX_EDGE_DENSITY:
                    ne = self._rng.choice(out_edges)
                    v.edge_id   = ne
                    v.position  = 0.0
                    self._queues[ne].append(v)
                # else vehicle leaves network (destination reached)

            self._queues[eid] = still_waiting

        self._cum_emissions += step_emissions
        self.step     += 1
        self.sim_time += SIM_STEP_SECONDS
        self.done      = self.step >= MAX_SIM_STEPS

        return self._snapshot()

    # ── Internal ─────────────────────────────────────────────────────────────

    def _snapshot(self) -> SimSnapshot:
        all_vehicles = [v for q in self._queues.values() for v in q]
        avg_wait = float(np.mean([v.waiting for v in all_vehicles])) if all_vehicles else 0.0

        return SimSnapshot(
            step           = self.step,
            sim_second     = self.sim_time,
            vehicles       = list(all_vehicles[:500]),   # Cap for payload size
            intersections  = list(self.intersections.values()),
            camera_data    = self._cameras.read(self.sim_time),
            transit_data   = self._transit.read(self.sim_time),
            rideshare_data = self._rideshare.read(self.sim_time),
            avg_wait       = round(avg_wait, 2),
            total_emissions= round(self._cum_emissions, 1),
            throughput     = self._throughput,
            episode_done   = self.done,
        )

    def get_node_positions(self) -> Dict[str, Tuple[float, float]]:
        return dict(self._nodes)

    def get_edges(self) -> Dict[str, dict]:
        return dict(self._edges)


# ─────────────────────────────────────────────────────────────────────────────
# SUMO / TraCI Engine (activated when USE_SUMO=true)
# ─────────────────────────────────────────────────────────────────────────────

class SUMOEngine:
    """
    Wraps the TraCI API to control a running SUMO simulation.
    Falls back to PythonSimEngine if TraCI import fails.
    """

    def __init__(self):
        try:
            import traci
            self._traci = traci
            self._connected = False
        except ImportError:
            raise RuntimeError(
                "traci package not found. Install it with: pip install traci"
            )

        self._py_feed_sim   = PythonSimEngine()   # for synthetic feeds only
        self.step           = 0
        self.sim_time       = 0.0
        self.done           = False
        self._cum_emissions = 0.0

    def reset(self) -> SimSnapshot:
        if self._connected:
            self._traci.close()
        sumo_cmd = [SUMO_BINARY, "-c", SUMO_CONFIG_FILE, "--no-warnings", "--no-step-log"]
        self._traci.start(sumo_cmd)
        self._connected = True
        self.step       = 0
        self.sim_time   = 0.0
        self.done       = False
        self._cum_emissions = 0.0
        self._py_feed_sim.reset()
        return self._snapshot()

    def step_sim(self, actions: Optional[Dict[str, List[float]]] = None) -> SimSnapshot:
        tc = self._traci

        # Apply signal actions
        if actions:
            for tl_id, green_list in actions.items():
                try:
                    phase = tc.trafficlight.getPhase(tl_id)
                    tc.trafficlight.setPhaseDuration(tl_id, float(green_list[0]))
                except Exception:
                    pass

        tc.simulationStep()
        self.step     += 1
        self.sim_time  = tc.simulation.getTime()
        self.done      = (self.step >= MAX_SIM_STEPS or
                          tc.simulation.getMinExpectedNumber() == 0)

        return self._snapshot()

    def _snapshot(self) -> SimSnapshot:
        tc = self._traci
        vehicles = []
        step_em  = 0.0
        for vid in tc.vehicle.getIDList()[:500]:
            spd    = tc.vehicle.getSpeed(vid)
            wait   = tc.vehicle.getWaitingTime(vid)
            co2    = tc.vehicle.getCO2Emission(vid)   # mg/s
            edge   = tc.vehicle.getRoadID(vid)
            pos    = tc.vehicle.getLanePosition(vid)
            step_em += co2 / 1000 * SIM_STEP_SECONDS  # convert mg→g
            vehicles.append(VehicleState(
                vid=vid, edge_id=edge, position=pos,
                speed=spd, waiting=wait, emissions=0.0,
            ))

        self._cum_emissions += step_em
        avg_wait = float(
            np.mean([v.waiting for v in vehicles])
        ) if vehicles else 0.0

        # Build intersection list from TraCI
        intersections = []
        for tlid in tc.trafficlight.getIDList():
            x, y = tc.junction.getPosition(tlid)
            intersections.append(Intersection(
                node_id      = tlid,
                lat          = y,
                lon          = x,
                phase_idx    = tc.trafficlight.getPhase(tlid),
                phase_elapsed= tc.trafficlight.getNextSwitch(tlid) - tc.simulation.getTime(),
            ))

        # Synthetic feeds (cameras / transit / rideshare don't come from TraCI)
        self._py_feed_sim.step_sim()
        feeds_snap = self._py_feed_sim._snapshot()

        return SimSnapshot(
            step            = self.step,
            sim_second      = self.sim_time,
            vehicles        = vehicles,
            intersections   = intersections,
            camera_data     = feeds_snap.camera_data,
            transit_data    = feeds_snap.transit_data,
            rideshare_data  = feeds_snap.rideshare_data,
            avg_wait        = round(avg_wait, 2),
            total_emissions = round(self._cum_emissions, 1),
            throughput      = tc.simulation.getDepartedNumber(),
            episode_done    = self.done,
        )

    def close(self):
        if self._connected:
            self._traci.close()
            self._connected = False


# ─────────────────────────────────────────────────────────────────────────────
# Factory
# ─────────────────────────────────────────────────────────────────────────────

def create_engine() -> PythonSimEngine | SUMOEngine:
    if USE_SUMO:
        try:
            return SUMOEngine()
        except (RuntimeError, Exception) as exc:
            print(f"[Engine] SUMO unavailable ({exc}). Falling back to Python engine.")
    return PythonSimEngine()
