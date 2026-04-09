"""
API Routes – REST endpoints
============================
GET  /api/status              → server / simulation status
GET  /api/network             → static graph (nodes + edges)
GET  /api/snapshot            → latest simulation snapshot
GET  /api/metrics             → RL training metrics
POST /api/train/start         → kick off background training
POST /api/train/stop          → stop training
POST /api/episode/start       → start a new live episode
GET  /api/transit             → current transit vehicle states
GET  /api/rideshare           → current rideshare zone states

── MANUAL CONTROL ─────────────────────────────────────────────────
POST /api/signal/set          → manually set green-time for an intersection
POST /api/signal/clear        → remove manual override, hand back to RL agent
GET  /api/signal/overrides    → list all active manual overrides
POST /api/signal/emergency    → flag an intersection as emergency (clears all others)
POST /api/signal/phase/next   → force next phase immediately
"""
from __future__ import annotations
import asyncio
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel

router = APIRouter(prefix="/api")

# ── These are injected at startup from main.py ────────────────────────────────
_state: Dict[str, Any] = {}


def register_state(state: dict):
    global _state
    _state = state


# ── Pydantic models ──────────────────────────────────────────────────────────

class TrainRequest(BaseModel):
    total_timesteps: int = 50_000
    n_envs: int = 1


# ── Manual Signal Control models ─────────────────────────────────────────────

class SignalSetRequest(BaseModel):
    """
    Manually override green-times for one intersection.

    Fields:
        intersection_id : e.g. 'N22'  (see GET /api/network for all node IDs)
        green_times     : list of seconds per approach, e.g. [45, 20, 45, 20]
                          Length must match the number of approaches at that node.
        lock            : if True the override persists until /api/signal/clear
                          if False it is applied for one step only
    """
    intersection_id: str
    green_times: list[float]
    lock: bool = True


class SignalClearRequest(BaseModel):
    intersection_id: str   # 'ALL' to clear every override


class EmergencyRequest(BaseModel):
    intersection_id: str
    enable: bool = True    # False → cancel emergency mode


class PhaseNextRequest(BaseModel):
    intersection_id: str   # force this intersection to jump to next phase now


# ── Helpers ──────────────────────────────────────────────────────────────────

def _snap_to_dict(snap) -> dict:
    """Convert a SimSnapshot to a JSON-serialisable dict."""
    if snap is None:
        return {}
    return {
        "step":           snap.step,
        "sim_second":     snap.sim_second,
        "avg_wait":       snap.avg_wait,
        "total_emissions":snap.total_emissions,
        "throughput":     snap.throughput,
        "episode_done":   snap.episode_done,
        "vehicles": [
            {
                "vid":      v.vid,
                "edge_id":  v.edge_id,
                "position": round(v.position, 1),
                "speed":    round(v.speed, 2),
                "waiting":  round(v.waiting, 1),
            }
            for v in snap.vehicles[:200]
        ],
        "intersections": [
            {
                "id":           i.node_id,
                "lat":          i.lat,
                "lon":          i.lon,
                "phase_idx":    i.phase_idx,
                "phase_elapsed":round(i.phase_elapsed, 1),
                "green_times":  i.green_times,
                "is_emergency": i.is_emergency,
            }
            for i in snap.intersections
        ],
        "camera_data": [
            {
                "edge_id":          c.edge_id,
                "vehicle_count":    c.vehicle_count,
                "density":          c.density,
                "mean_speed_kmh":   c.mean_speed_kmh,
                "congestion_level": c.congestion_level,
            }
            for c in snap.camera_data[:50]
        ],
    }


# ── Routes ───────────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────────────────────
# MANUAL TRAFFIC SIGNAL CONTROL ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/signal/set")
async def signal_set(req: SignalSetRequest):
    """
    Manually set the green-time for every approach at one intersection.

    Example body:
        { "intersection_id": "N22", "green_times": [50, 15, 50, 15], "lock": true }

    • intersection_id : node ID from GET /api/network  (e.g. N00, N11, N44)
    • green_times     : one value per incoming road approach (seconds, 10–120)
    • lock            : true  → stays overridden across steps until you call /signal/clear
                        false → applied for one simulation tick only
    """
    engine = _state.get("engine")
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not initialised")

    nid = req.intersection_id
    inx = engine.intersections.get(nid) if hasattr(engine, "intersections") else None
    if inx is None:
        raise HTTPException(
            status_code=404,
            detail=f"Intersection '{nid}' not found. "
                   f"Use GET /api/network to see all node IDs."
        )

    # Clamp each green time to safe range
    clamped = [max(10.0, min(120.0, float(gt))) for gt in req.green_times]

    # Apply immediately to the live intersection
    for i, gt in enumerate(clamped):
        if i < len(inx.green_times):
            inx.green_times[i] = gt

    # Store in shared override dict so the sim-loop keeps applying it
    if req.lock:
        _state.setdefault("manual_overrides", {})[nid] = clamped
    else:
        _state.get("manual_overrides", {}).pop(nid, None)

    return {
        "status":          "applied",
        "intersection_id": nid,
        "green_times":     clamped,
        "locked":          req.lock,
        "approaches":      len(inx.approaches),
        "phase_idx":       inx.phase_idx,
    }


@router.post("/signal/clear")
async def signal_clear(req: SignalClearRequest):
    """
    Remove a manual override so the RL agent regains control.

    • intersection_id: specific node ID  OR  'ALL' to clear every override
    """
    overrides = _state.get("manual_overrides", {})
    if req.intersection_id.upper() == "ALL":
        overrides.clear()
        return {"status": "cleared", "cleared": "ALL"}
    else:
        removed = overrides.pop(req.intersection_id, None)
        if removed is None:
            raise HTTPException(
                status_code=404,
                detail=f"No manual override found for '{req.intersection_id}'"
            )
        return {"status": "cleared", "cleared": req.intersection_id}


@router.get("/signal/overrides")
async def signal_overrides():
    """
    List all intersections currently under manual control.
    Returns a dict: { intersection_id: [green_time_0, green_time_1, ...] }
    """
    return _state.get("manual_overrides", {})


@router.post("/signal/emergency")
async def signal_emergency(req: EmergencyRequest):
    """
    Toggle emergency mode on an intersection.
    When enabled:
      • The intersection glows red/alert in the dashboard
      • Its green_times are forced to [120, 5, 120, 5] (long green for main approach)
      • All other intersections switch to minimum green so the emergency
        corridor clears faster

    Example body:
        { "intersection_id": "N22", "enable": true }
    """
    engine = _state.get("engine")
    if not engine or not hasattr(engine, "intersections"):
        raise HTTPException(status_code=503, detail="Engine not initialised")

    nid = req.intersection_id
    if nid not in engine.intersections:
        raise HTTPException(status_code=404, detail=f"Intersection '{nid}' not found")

    if req.enable:
        # Mark the emergency intersection
        for ix_id, inx in engine.intersections.items():
            inx.is_emergency = (ix_id == nid)

        # Give long green to main approach at emergency node
        emg_inx = engine.intersections[nid]
        emg_inx.green_times = [120.0 if i == 0 else 5.0
                                for i in range(len(emg_inx.green_times))]
        _state.setdefault("manual_overrides", {})[nid] = emg_inx.green_times

        return {"status": "emergency_ON", "intersection_id": nid}
    else:
        # Cancel emergency
        engine.intersections[nid].is_emergency = False
        _state.get("manual_overrides", {}).pop(nid, None)
        return {"status": "emergency_OFF", "intersection_id": nid}


@router.post("/signal/phase/next")
async def signal_phase_next(req: PhaseNextRequest):
    """
    Force an intersection to jump to its NEXT phase immediately (skip remaining green).

    Example body:
        { "intersection_id": "N33" }
    """
    engine = _state.get("engine")
    if not engine or not hasattr(engine, "intersections"):
        raise HTTPException(status_code=503, detail="Engine not initialised")

    nid = req.intersection_id
    inx = engine.intersections.get(nid)
    if inx is None:
        raise HTTPException(status_code=404, detail=f"Intersection '{nid}' not found")

    # Force phase switch
    inx.phase_idx     = (inx.phase_idx + 1) % max(1, len(inx.approaches))
    inx.phase_elapsed = 0.0

    return {
        "status":           "phase_advanced",
        "intersection_id":  nid,
        "new_phase_idx":    inx.phase_idx,
        "new_green_edge":   inx.current_phase,
    }


# ─────────────────────────────────────────────────────────────────────────────

@router.get("/status")
async def status():
    sim = _state.get("engine")
    agent = _state.get("agent")
    return {
        "status":       "running",
        "engine_type":  type(sim).__name__ if sim else "none",
        "agent_algo":   _state.get("algo", "PPO"),
        "model_loaded": _state.get("model_loaded", False),
        "sim_step":     sim.step if sim else 0,
        "training":     _state.get("training", False),
    }


@router.get("/network")
async def get_network():
    engine = _state.get("engine")
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not initialised")
    nodes  = engine.get_node_positions()
    edges  = engine.get_edges()
    return {
        "nodes": [
            {"id": nid, "lat": lat, "lon": lon}
            for nid, (lat, lon) in nodes.items()
        ],
        "edges": [
            {
                "id":     eid,
                "from":   edata["from"],
                "to":     edata["to"],
                "length": edata["length"],
            }
            for eid, edata in edges.items()
        ],
    }


@router.get("/snapshot")
async def get_snapshot():
    snap = _state.get("current_snapshot")
    return _snap_to_dict(snap)


@router.get("/metrics")
async def get_metrics():
    return _state.get("metrics", {})


@router.get("/transit")
async def get_transit():
    snap = _state.get("current_snapshot")
    if not snap:
        return []
    return [
        {
            "vehicle_id": t.vehicle_id,
            "route_id":   t.route_id,
            "line_type":  t.line_type,
            "lat":        round(t.lat, 6),
            "lon":        round(t.lon, 6),
            "occupancy":  round(t.occupancy, 2),
            "delay_s":    t.delay_s,
            "next_stop":  t.next_stop,
        }
        for t in snap.transit_data
    ]


@router.get("/rideshare")
async def get_rideshare():
    snap = _state.get("current_snapshot")
    if not snap:
        return []
    return [
        {
            "zone_id":       r.zone_id,
            "lat":           round(r.lat, 6),
            "lon":           round(r.lon, 6),
            "pickup_demand": r.pickup_demand,
            "drop_demand":   r.drop_demand,
            "active_rides":  r.active_rides,
            "surge_factor":  r.surge_factor,
        }
        for r in snap.rideshare_data
    ]


@router.post("/train/start")
async def start_training(req: TrainRequest, background_tasks: BackgroundTasks):
    if _state.get("training"):
        raise HTTPException(status_code=409, detail="Training already running")
    _state["training"] = True

    def _train():
        try:
            agent = _state.get("agent")
            if agent:
                agent.train(n_envs=req.n_envs)
                _state["model_loaded"] = True
        finally:
            _state["training"] = False

    background_tasks.add_task(_train)
    return {"status": "training started"}


@router.post("/train/stop")
async def stop_training():
    _state["training"] = False
    return {"status": "stop signal sent"}


@router.post("/episode/start")
async def start_episode(background_tasks: BackgroundTasks):
    background_tasks.add_task(_run_episode)
    return {"status": "episode started"}


async def _run_episode():
    """Background task: run one full episode, update shared state each step."""
    agent  = _state.get("agent")
    engine = _state.get("engine")
    if not engine:
        return

    snap = engine.reset()
    _state["current_snapshot"] = snap

    env = _state.get("rl_env")
    if not env:
        return

    obs, _ = env.reset()
    done   = False
    broadcast = _state.get("broadcast_fn")

    while not done:
        action   = agent.predict(obs) if agent else None
        if action is None:
            import numpy as np
            from rl.environment import ACTION_DIM
            action = np.zeros(ACTION_DIM, dtype="float32")

        obs, reward, terminated, truncated, info = env.step(action)
        done = terminated or truncated
        snap = env.current_snapshot
        if snap:
            _state["current_snapshot"] = snap
            _state["metrics"].update(info)
            _state["metrics"]["ep_reward"] = _state["metrics"].get("ep_reward", 0) + reward
        if broadcast:
            await broadcast()
        await asyncio.sleep(0.05)   # ~20 fps
