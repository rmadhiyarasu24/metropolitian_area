import React, { useMemo } from 'react'
import {
  LineChart, Line, AreaChart, Area,
  XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from 'recharts'
import type { WSPayload } from '../types'

interface Props {
  history: Array<{ step: number; avgWait: number; emissions: number; throughput: number; reward: number }>
  payload: WSPayload | null
}

const CustomTooltip = ({ active, payload, label }: any) => {
  if (!active || !payload?.length) return null
  return (
    <div style={{ background: 'rgba(8,15,30,0.95)', border: '1px solid rgba(0,212,255,0.2)', borderRadius: 6, padding: '6px 10px', fontSize: 11, fontFamily: "'JetBrains Mono',monospace" }}>
      <div style={{ color: '#7a9bbf', marginBottom: 3 }}>Step {label}</div>
      {payload.map((p: any) => (
        <div key={p.name} style={{ color: p.color }}>{p.name}: {typeof p.value === 'number' ? p.value.toFixed(2) : p.value}</div>
      ))}
    </div>
  )
}

export default function MetricsPanel({ history, payload }: Props) {
  const recent = history.slice(-60)

  const stats = useMemo(() => {
    if (history.length === 0) return { avgWait: 0, emissions: 0, throughput: 0, reward: 0 }
    const last = history[history.length - 1]
    return last
  }, [history])

  const congestionPct = payload?.metrics?.congestion_pct ?? 0

  return (
    <>
      {/* KPI tiles */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">⚡ Live KPIs</span>
          <span className="badge badge-cyan">{payload ? 'LIVE' : '—'}</span>
        </div>
        <div className="kpi-grid">
          <div className="kpi">
            <div className="kpi-label">Avg Wait</div>
            <div className="kpi-value val-amber">
              {stats.avgWait.toFixed(1)}<span className="kpi-unit">s</span>
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Throughput</div>
            <div className="kpi-value val-green">
              {(payload?.throughput ?? 0)}<span className="kpi-unit">/step</span>
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">CO₂ Total</div>
            <div className="kpi-value val-red">
              {(stats.emissions / 1000).toFixed(1)}<span className="kpi-unit">kg</span>
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Episode Reward</div>
            <div className="kpi-value val-purple">
              {(payload?.metrics?.ep_reward ?? 0).toFixed(0)}
            </div>
          </div>
        </div>
      </div>

      {/* Congestion bar */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">🚦 Congestion</span>
          <span className={`badge ${congestionPct > 70 ? 'badge-red' : congestionPct > 40 ? 'badge-amber' : 'badge-green'}`}>
            {congestionPct.toFixed(0)}%
          </span>
        </div>
        <div className="progress-bar">
          <div
            className="progress-fill"
            style={{
              width: `${Math.min(100, congestionPct)}%`,
              background: congestionPct > 70
                ? 'linear-gradient(90deg,#ff4d6d,#ff0040)'
                : congestionPct > 40
                  ? 'linear-gradient(90deg,#ffb347,#ff8000)'
                  : 'linear-gradient(90deg,#39ff8e,#00ffaa)',
            }}
          />
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, fontSize: 10, color: 'var(--text-muted)', fontFamily: 'monospace' }}>
          <span>Vehicles: {payload?.vehicles?.length ?? 0}</span>
          <span>Step: {payload?.step ?? 0}</span>
          <span>Sim T: {Math.floor((payload?.sim_second ?? 0) / 60)}:{String(Math.floor((payload?.sim_second ?? 0) % 60)).padStart(2,'0')}</span>
        </div>
      </div>

      {/* Average wait chart */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">⏱ Avg Wait Time</span>
        </div>
        <div className="chart-wrap">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={recent}>
              <defs>
                <linearGradient id="waitGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor="#ffb347" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#ffb347" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(0,212,255,0.05)" />
              <XAxis dataKey="step" hide />
              <YAxis domain={[0, 'auto']} tick={{ fontSize: 9, fill: '#3a5070' }} width={28} />
              <Tooltip content={<CustomTooltip />} />
              <Area type="monotone" dataKey="avgWait" name="Wait(s)" stroke="#ffb347" fill="url(#waitGrad)" dot={false} strokeWidth={1.5} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Emissions chart */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">🌿 CO₂ Emissions</span>
        </div>
        <div className="chart-wrap">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={recent}>
              <defs>
                <linearGradient id="emGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor="#ff4d6d" stopOpacity={0.25}/>
                  <stop offset="95%" stopColor="#ff4d6d" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(0,212,255,0.05)" />
              <XAxis dataKey="step" hide />
              <YAxis tick={{ fontSize: 9, fill: '#3a5070' }} width={38} tickFormatter={(v: number) => `${(v/1000).toFixed(1)}k`} />
              <Tooltip content={<CustomTooltip />} />
              <Area type="monotone" dataKey="emissions" name="CO₂(g)" stroke="#ff4d6d" fill="url(#emGrad)" dot={false} strokeWidth={1.5} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Throughput chart */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">📈 Throughput</span>
        </div>
        <div className="chart-wrap">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={recent}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(0,212,255,0.05)" />
              <XAxis dataKey="step" hide />
              <YAxis tick={{ fontSize: 9, fill: '#3a5070' }} width={28} />
              <Tooltip content={<CustomTooltip />} />
              <Line type="monotone" dataKey="throughput" name="Vehicles" stroke="#39ff8e" dot={false} strokeWidth={1.5} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* RL Reward chart */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">🤖 RL Episode Reward</span>
        </div>
        <div className="chart-wrap">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={recent}>
              <defs>
                <linearGradient id="rwGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor="#b84fff" stopOpacity={0.25}/>
                  <stop offset="95%" stopColor="#b84fff" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(0,212,255,0.05)" />
              <XAxis dataKey="step" hide />
              <YAxis tick={{ fontSize: 9, fill: '#3a5070' }} width={40} />
              <Tooltip content={<CustomTooltip />} />
              <Area type="monotone" dataKey="reward" name="Reward" stroke="#b84fff" fill="url(#rwGrad)" dot={false} strokeWidth={1.5} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </>
  )
}
