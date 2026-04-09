import React, { useState, useEffect, useRef } from 'react'
import type { ConnectionState } from '../hooks/useWebSocket'

interface Props {
  connState: ConnectionState
}

type LogEntry = { msg: string; level: 'info' | 'warn' | 'ok' | 'error'; ts: string }

function fmt(d: Date) {
  return `${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}:${String(d.getSeconds()).padStart(2,'0')}`
}

export default function ActionLog({ connState }: Props) {
  const [logs, setLogs] = useState<LogEntry[]>([
    { msg: 'NOVA Digital Twin initialising…', level: 'info', ts: fmt(new Date()) },
    { msg: 'Connecting to simulation engine…', level: 'info', ts: fmt(new Date()) },
  ])

  const prevConn = useRef<ConnectionState>('connecting')

  useEffect(() => {
    if (connState !== prevConn.current) {
      prevConn.current = connState
      const msgs: Record<ConnectionState, { msg: string; level: LogEntry['level'] }> = {
        open:       { msg: 'WebSocket connected. Simulation streaming LIVE.', level: 'ok' },
        closed:     { msg: 'WebSocket closed. Retrying…', level: 'warn' },
        error:      { msg: 'WebSocket error. Check backend.', level: 'error' },
        connecting: { msg: 'Connecting to backend…', level: 'info' },
      }
      const entry = msgs[connState]
      if (entry) {
        setLogs(prev => [...prev.slice(-30), { ...entry, ts: fmt(new Date()) }])
      }
    }
  }, [connState])

  // Periodic simulation event logs
  useEffect(() => {
    const events = [
      { msg: 'RL agent adjusted N23 green phase → 42s', level: 'ok' as const },
      { msg: 'Camera: GRIDLOCK on edge N11_N12', level: 'warn' as const },
      { msg: 'Bus route R04 delayed +87s → rerouting', level: 'warn' as const },
      { msg: 'Rideshare surge x2.4 in zone N33', level: 'info' as const },
      { msg: 'PPO policy updated (timestep 1024)', level: 'info' as const },
      { msg: 'Peak-hour traffic wave detected', level: 'warn' as const },
      { msg: 'Signal coordination: N12–N22 synced', level: 'ok' as const },
      { msg: 'CO₂ emission -12% vs baseline', level: 'ok' as const },
    ]
    const id = setInterval(() => {
      const e = events[Math.floor(Math.random() * events.length)]
      setLogs(prev => [...prev.slice(-30), { ...e, ts: fmt(new Date()) }])
    }, 3500)
    return () => clearInterval(id)
  }, [])

  return (
    <div className="card animate-fade">
      <div className="card-header">
        <span className="card-title">📋 Event Log</span>
      </div>
      <div className="action-log">
        {[...logs].reverse().map((l, i) => (
          <div key={i} className={`log-line ${l.level}`}>
            <span style={{ color: 'var(--text-muted)', marginRight: 6 }}>{l.ts}</span>
            {l.msg}
          </div>
        ))}
      </div>
    </div>
  )
}
