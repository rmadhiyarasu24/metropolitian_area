import React, { useState, useEffect, useCallback } from 'react'
import './index.css'
import { useWebSocket } from './hooks/useWebSocket'
import { useNetwork }   from './hooks/useNetwork'
import CityMap          from './components/CityMap'
import MetricsPanel     from './components/MetricsPanel'
import TrafficLightStatus from './components/TrafficLightStatus'
import LiveFeed         from './components/LiveFeed'
import ActionLog        from './components/ActionLog'
import type { WSPayload } from './types'

// ── History accumulator ──────────────────────────────────────────────────────
type HistoryEntry = {
  step: number
  avgWait: number
  emissions: number
  throughput: number
  reward: number
}

const MAX_HISTORY = 200

function formatSimTime(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = Math.floor(seconds % 60)
  return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`
}

export default function App() {
  const { payload, connState, send } = useWebSocket()
  const network = useNetwork()

  const [history, setHistory] = useState<HistoryEntry[]>([])
  const [trainingActive, setTrainingActive] = useState(false)

  // Accumulate history
  useEffect(() => {
    if (!payload || payload.type !== 'state') return
    setHistory(prev => {
      const entry: HistoryEntry = {
        step:       payload.step,
        avgWait:    payload.avg_wait,
        emissions:  payload.total_emissions,
        throughput: payload.throughput,
        reward:     payload.metrics?.ep_reward ?? 0,
      }
      const next = [...prev, entry]
      return next.length > MAX_HISTORY ? next.slice(-MAX_HISTORY) : next
    })
  }, [payload])

  const handleTrain = useCallback(async () => {
    setTrainingActive(true)
    try {
      await fetch('/api/train/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ total_timesteps: 50000, n_envs: 1 }),
      })
    } finally {
      // Will auto-unset when training completes
      setTimeout(() => setTrainingActive(false), 3000)
    }
  }, [])

  const handleEpisode = useCallback(async () => {
    await fetch('/api/episode/start', { method: 'POST' })
  }, [])

  const simTime = payload?.sim_second ?? 0
  const step    = payload?.step ?? 0
  const connections = connState === 'open' ? 'live' : connState === 'connecting' ? 'idle' : 'error'

  return (
    <div className="app">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <header className="header">
        <div className="header-brand">
          <div className="header-logo">N</div>
          <div>
            <div className="header-title">NOVA Digital Twin</div>
            <div className="header-subtitle">Metropolitan Traffic Intelligence</div>
          </div>
        </div>

        <div className="header-status">
          <div className="status-pill">
            <div className={`status-dot ${connections}`} />
            {connState === 'open' ? 'STREAMING' : connState.toUpperCase()}
          </div>
          <div className="status-pill">🤖 PPO Agent</div>
          <div className="status-pill">Step {step}</div>
          <button
            id="btn-train"
            className="btn btn-cyan"
            onClick={handleTrain}
            disabled={trainingActive}
          >
            {trainingActive ? '⏳ Training…' : '🧠 Train Agent'}
          </button>
          <button
            id="btn-episode"
            className="btn btn-amber"
            onClick={handleEpisode}
          >
            ▶ New Episode
          </button>
        </div>
      </header>

      {/* ── Left sidebar ───────────────────────────────────────────────────── */}
      <aside className="sidebar">
        <TrafficLightStatus intersections={payload?.intersections ?? []} />
        <div className="divider" />
        <LiveFeed
          transit={payload?.transit_data ?? []}
          rideshare={payload?.rideshare_data ?? []}
        />
        <div className="divider" />
        <ActionLog connState={connState} />
      </aside>

      {/* ── Map area ───────────────────────────────────────────────────────── */}
      <main className="map-container">
        <div className="city-grid-container">
          {/* Corner accent decorations */}
          <div className="corner-accent tl" />
          <div className="corner-accent tr" />
          <div className="corner-accent bl" />
          <div className="corner-accent br" />

          <CityMap network={network} payload={payload} />

          {/* Simulation clock overlay */}
          <div className="map-overlay-clock">
            SIM {formatSimTime(simTime)}
          </div>

          {/* Legend */}
          <div className="map-legend">
            <div className="legend-item"><div className="legend-dot" style={{ background: '#0f2a48' }} />Free flow</div>
            <div className="legend-item"><div className="legend-dot" style={{ background: '#1a3a60' }} />Moderate</div>
            <div className="legend-item"><div className="legend-dot" style={{ background: '#4a2010' }} />Congested</div>
            <div className="legend-item"><div className="legend-dot" style={{ background: '#7a1020' }} />Gridlock</div>
            <div className="divider" style={{ margin: '4px 0' }} />
            <div className="legend-item"><div className="legend-dot" style={{ background: '#00d4ff' }} />Vehicle</div>
            <div className="legend-item"><div className="legend-dot" style={{ background: '#b84fff' }} />Bus</div>
            <div className="legend-item"><div className="legend-dot" style={{ background: '#ffb347' }} />Metro</div>
          </div>
        </div>
      </main>

      {/* ── Right panel ────────────────────────────────────────────────────── */}
      <aside className="right-panel">
        <MetricsPanel history={history} payload={payload} />
      </aside>

      {/* ── Connection banner ──────────────────────────────────────────────── */}
      {connState !== 'open' && (
        <div className="connection-banner" id="conn-banner">
          ⚠ Backend disconnected – {connState}
        </div>
      )}
    </div>
  )
}
