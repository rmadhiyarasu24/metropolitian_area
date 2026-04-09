"""
Gymnasium Environment – Urban Traffic Control
=============================================

State space (per intersection, flattened):
  For each intersection (N_INTERSECTIONS):
    - queue_density       (0..1)  avg density of incoming edges
    - avg_wait_norm       (0..1)  normalised average waiting time
    - phase_elapsed_norm  (0..1)  how far through current green phase
    - transit_delay_norm  (0..1)  nearest transit vehicle delay
    - rideshare_demand    (0..1)  rideshare pickup pressure in zone

Action space (Multi-Binary / Continuous):
  For each intersection: green-time adjustments per approach
  Represented as a flattened Box in [-1, 1] normalised range,
  then mapped to [MIN_GREEN_TIME, MAX_GREEN_TIME].

The environment wraps the simulation engine and can operate in
both training (fast, no HTTP) and inference modes.
"""
from __future__ import annotations
import asyncio
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import gymnasium as gym
from gymnasium import spaces

from config import (
    GRID_ROWS, GRID_COLS, MIN_GREEN_TIME, MAX_GREEN_TIME,
    MAX_SIM_STEPS, SIM_STEP_SECONDS,
)
from simulation.engine import create_engine, SimSnapshot
from rl.reward import compute_reward, info_dict


# Number of intersections derived from grid
N_INTERSECTIONS = GRID_ROWS * GRID_COLS

# Max approaches per intersection (4 for full grid node)
MAX_APPROACHES  = 4

# Features per intersection
N_FEATURES_PER_INT = 5

OBS_DIM    = N_INTERSECTIONS * N_FEATURES_PER_INT
ACTION_DIM = N_INTERSECTIONS * MAX_APPROACHES   # green time per approach


class UrbanTrafficEnv(gym.Env):
    """
    OpenAI Gym-compatible environment for urban traffic control.
    Compatible with Stable-Baselines3 PPO and DQN.
    """

    metadata = {"render_modes": ["human"]}

    def __init__(self, render_mode: Optional[str] = None):
        super().__init__()
        self.render_mode         = render_mode
        self._engine             = create_engine()
        self._last_snapshot: Optional[SimSnapshot] = None
        self._current_snapshot:  Optional[SimSnapshot] = None
        self._step_count         = 0

        # ── Observation space ────────────────────────────────────────────────
        self.observation_space = spaces.Box(
            low   = 0.0,
            high  = 1.0,
            shape = (OBS_DIM,),
            dtype = np.float32,
        )

        # ── Action space (continuous green-time offsets) ──────────────────
        self.action_space = spaces.Box(
            low   = -1.0,
            high  =  1.0,
            shape = (ACTION_DIM,),
            dtype = np.float32,
        )

    # ── Gym API ──────────────────────────────────────────────────────────────

    def reset(
        self,
        *,
        seed: Optional[int] = None,
        options: Optional[dict] = None,
    ) -> Tuple[np.ndarray, dict]:
        super().reset(seed=seed)
        snap = self._engine.reset()
        self._current_snapshot = snap
        self._last_snapshot    = snap
        self._step_count       = 0
        obs = self._extract_obs(snap)
        return obs, {}

    def step(
        self,
        action: np.ndarray,
    ) -> Tuple[np.ndarray, float, bool, bool, dict]:
        # Translate flat action vector → per-intersection green-time dicts
        actions_dict = self._decode_action(action)

        self._last_snapshot    = self._current_snapshot
        snap = self._engine.step_sim(actions_dict)
        self._current_snapshot = snap
        self._step_count      += 1

        obs     = self._extract_obs(snap)
        reward  = compute_reward(self._last_snapshot, snap)
        info    = info_dict(self._last_snapshot, snap, reward)
        terminated = snap.episode_done
        truncated  = False

        return obs, reward, terminated, truncated, info

    def render(self):
        if self.render_mode == "human" and self._current_snapshot:
            s = self._current_snapshot
            print(
                f"[Step {s.step:4d}] "
                f"Vehicles={len(s.vehicles):3d}  "
                f"AvgWait={s.avg_wait:5.1f}s  "
                f"Emissions={s.total_emissions:8.1f}g  "
                f"Throughput={s.throughput}"
            )

    def close(self):
        if hasattr(self._engine, "close"):
            self._engine.close()

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _extract_obs(self, snap: SimSnapshot) -> np.ndarray:
        """
        Build a normalised flat observation vector from the snapshot.
        """
        obs = np.zeros(OBS_DIM, dtype=np.float32)
        inx_list = list(snap.intersections)
        inx_by_id = {i.node_id: i for i in inx_list}
        camera_by_edge = {c.edge_id: c for c in snap.camera_data}

        # Global transit / rideshare features
        avg_transit_delay = (
            float(np.mean([t.delay_s for t in snap.transit_data])) / 600.0
            if snap.transit_data else 0.0
        )
        avg_rideshare = (
            float(np.mean([r.pickup_demand for r in snap.rideshare_data])) / 10.0
            if snap.rideshare_data else 0.0
        )

        for idx, inx in enumerate(inx_list[:N_INTERSECTIONS]):
            base = idx * N_FEATURES_PER_INT

            # Queue density from camera readings on incoming edges
            densities = [
                camera_by_edge[e].density / 150.0
                for e in inx.approaches
                if e in camera_by_edge
            ]
            queue_den = float(np.mean(densities)) if densities else 0.0

            # Vehicles waiting at this intersection
            wait_v = [v for v in snap.vehicles if v.edge_id in inx.approaches and v.speed < 0.5]
            avg_wait_norm = min(1.0, (float(np.mean([v.waiting for v in wait_v])) / 120.0)
                                if wait_v else 0.0)

            # Phase elapsed normalised
            phase_norm = min(1.0,
                inx.phase_elapsed / max(1, inx.current_green_time())
                if hasattr(inx, "phase_elapsed") else 0.0
            )

            obs[base + 0] = np.clip(queue_den, 0, 1)
            obs[base + 1] = np.clip(avg_wait_norm, 0, 1)
            obs[base + 2] = np.clip(phase_norm, 0, 1)
            obs[base + 3] = np.clip(avg_transit_delay, 0, 1)
            obs[base + 4] = np.clip(avg_rideshare, 0, 1)

        return obs

    def _decode_action(self, action: np.ndarray) -> Dict[str, List[float]]:
        """
        Convert the flat [-1,1] action vector to a dict:
          {intersection_id: [green_time_approach_0, ...]}
        """
        actions_dict: Dict[str, List[float]] = {}
        inx_list = list(self._current_snapshot.intersections) if self._current_snapshot else []

        for idx, inx in enumerate(inx_list[:N_INTERSECTIONS]):
            base = idx * MAX_APPROACHES
            green_list = []
            for k in range(len(inx.approaches)):
                raw = float(action[min(base + k, ACTION_DIM - 1)])
                # Map [-1,1] → [MIN, MAX]
                gt  = MIN_GREEN_TIME + (raw + 1.0) / 2.0 * (MAX_GREEN_TIME - MIN_GREEN_TIME)
                green_list.append(gt)
            if green_list:
                actions_dict[inx.node_id] = green_list

        return actions_dict

    @property
    def current_snapshot(self) -> Optional[SimSnapshot]:
        return self._current_snapshot
