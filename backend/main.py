"""
main.py – FastAPI Application Entry Point
==========================================
  • Creates the simulation engine once at startup
  • Creates the RL agent and tries to load a checkpoint
  • Starts a background simulation loop
  • Mounts REST routes + WebSocket endpoint
  • Serves the frontend static files (if built)
"""
from __future__ import annotations
import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config import API_HOST, API_PORT, WS_BROADCAST_HZ, RL_ALGORITHM, MODEL_SAVE_PATH
from simulation.engine import create_engine
from rl.environment import UrbanTrafficEnv, ACTION_DIM
from rl.agent import TrafficAgent
from api.routes import router, register_state
from api.websocket import manager, make_ws_payload

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
logger = logging.getLogger("main")

# ── Shared state (singleton, passed into route handlers) ─────────────────────
_state: Dict[str, Any] = {
    "engine":           None,
    "rl_env":           None,
    "agent":            None,
    "current_snapshot": None,
    "metrics":          {},
    "training":         False,
    "model_loaded":     False,
    "algo":             RL_ALGORITHM,
    "broadcast_fn":     None,
}


# ── Background simulation loop ───────────────────────────────────────────────

async def _sim_loop():
    """
    Continuously steps the RL environment and broadcasts state
    to all connected WebSocket clients.
    """
    env    = _state["rl_env"]
    agent  = _state["agent"]
    obs, _ = env.reset()
    snap   = env.current_snapshot
    _state["current_snapshot"] = snap
    _state["metrics"]          = {}

    dt = 1.0 / WS_BROADCAST_HZ
    done = False

    while True:
        if done:
            obs, _ = env.reset()
            snap = env.current_snapshot
            _state["current_snapshot"] = snap
            _state["metrics"]["ep_reward"] = 0.0
            done = False

        action = agent.predict(obs)
        obs, reward, terminated, truncated, info = env.step(action)
        done = terminated or truncated
        snap = env.current_snapshot

        if snap:
            _state["current_snapshot"] = snap
            _state["metrics"].update(info)
            _state["metrics"]["ep_reward"] = (
                _state["metrics"].get("ep_reward", 0) + reward
            )

        payload = make_ws_payload(_state)
        await manager.broadcast(payload)
        await asyncio.sleep(dt)


# ── Lifespan (startup / shutdown) ────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=== Digital Twin Transportation System starting up ===")

    # Engine
    engine = create_engine()
    engine.reset()
    _state["engine"] = engine
    logger.info(f"Simulation engine: {type(engine).__name__}")

    # RL environment
    rl_env = UrbanTrafficEnv()
    rl_env.reset()
    _state["rl_env"] = rl_env

    # Agent
    agent = TrafficAgent(metrics_store=_state["metrics"])
    loaded = agent.load()
    _state["agent"]       = agent
    _state["model_loaded"]= loaded
    logger.info(f"RL agent ({RL_ALGORITHM}) – model loaded: {loaded}")

    # Register shared state with REST routes
    register_state(_state)

    # Start background sim loop
    loop_task = asyncio.create_task(_sim_loop(), name="sim_loop")

    yield  # ─── Running ────────────────────────────────────────────────────

    logger.info("Shutting down …")
    loop_task.cancel()
    try:
        await loop_task
    except asyncio.CancelledError:
        pass


# ── Application ──────────────────────────────────────────────────────────────

app = FastAPI(
    title       = "Digital Twin Transportation API",
    description = "Real-time traffic control via Reinforcement Learning",
    version     = "1.0.0",
    lifespan    = lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["*"],
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)

# REST routes
app.include_router(router)


# ── WebSocket endpoint ────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await manager.connect(ws)
    try:
        while True:
            # Keep connection alive; data is pushed by the sim loop
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)


# ── Serve built frontend (optional) ──────────────────────────────────────────
_frontend_dist = Path(__file__).parent.parent / "frontend" / "dist"
if _frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")


# ── Dev entry point ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=API_HOST, port=API_PORT, reload=False)
