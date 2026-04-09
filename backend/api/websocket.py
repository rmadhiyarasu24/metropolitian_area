"""
WebSocket Manager
=================
Manages active frontend connections and broadcasts the latest
simulation snapshot at a configurable frequency.
"""
from __future__ import annotations
import asyncio
import json
import logging
from typing import Any, Dict, List, Set

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger("api.ws")


def _serialise(obj: Any) -> Any:
    """Recursively make an object JSON-serialisable."""
    if hasattr(obj, "__dict__"):
        return {k: _serialise(v) for k, v in obj.__dict__.items()
                if not k.startswith("_")}
    if isinstance(obj, (list, tuple)):
        return [_serialise(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _serialise(v) for k, v in obj.items()}
    if isinstance(obj, float):
        return round(obj, 4)
    return obj


class ConnectionManager:
    def __init__(self):
        self._active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self._active.add(ws)
        logger.info(f"WS connected; total={len(self._active)}")

    def disconnect(self, ws: WebSocket):
        self._active.discard(ws)
        logger.info(f"WS disconnected; total={len(self._active)}")

    async def broadcast(self, payload: dict):
        dead: List[WebSocket] = []
        raw = json.dumps(payload, default=str)
        for ws in list(self._active):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


def make_ws_payload(state: Dict[str, Any]) -> dict:
    """Build the payload dict pushed to all connected frontends."""
    snap    = state.get("current_snapshot")
    metrics = state.get("metrics", {})

    if snap is None:
        return {"type": "ping", "metrics": metrics}

    vehicles_out = [
        {
            "vid":      v.vid,
            "edge_id":  v.edge_id,
            "position": round(v.position, 1),
            "speed":    round(v.speed, 2),
            "waiting":  round(v.waiting, 1),
        }
        for v in snap.vehicles[:300]
    ]

    intersections_out = [
        {
            "id":           i.node_id,
            "lat":          round(i.lat, 6),
            "lon":          round(i.lon, 6),
            "phase_idx":    i.phase_idx,
            "phase_elapsed":round(i.phase_elapsed, 1),
            "green_times":  [round(g, 1) for g in i.green_times],
            "is_emergency": i.is_emergency,
        }
        for i in snap.intersections
    ]

    camera_out = [
        {
            "edge_id":          c.edge_id,
            "density":          c.density,
            "mean_speed_kmh":   c.mean_speed_kmh,
            "congestion_level": c.congestion_level,
        }
        for c in snap.camera_data[:80]
    ]

    transit_out = [
        {
            "vehicle_id": t.vehicle_id,
            "route_id":   t.route_id,
            "line_type":  t.line_type,
            "lat":        round(t.lat, 6),
            "lon":        round(t.lon, 6),
            "occupancy":  round(t.occupancy, 2),
            "delay_s":    round(t.delay_s, 1),
        }
        for t in snap.transit_data
    ]

    rideshare_out = [
        {
            "zone_id":       r.zone_id,
            "lat":           round(r.lat, 6),
            "lon":           round(r.lon, 6),
            "pickup_demand": r.pickup_demand,
            "surge_factor":  r.surge_factor,
        }
        for r in snap.rideshare_data
    ]

    return {
        "type":         "state",
        "step":          snap.step,
        "sim_second":    snap.sim_second,
        "avg_wait":      snap.avg_wait,
        "total_emissions":snap.total_emissions,
        "throughput":    snap.throughput,
        "episode_done":  snap.episode_done,
        "vehicles":      vehicles_out,
        "intersections": intersections_out,
        "camera_data":   camera_out,
        "transit_data":  transit_out,
        "rideshare_data":rideshare_out,
        "metrics":       metrics,
    }
