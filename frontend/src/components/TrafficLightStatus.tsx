import React from 'react'
import type { Intersection } from '../types'

interface Props {
  intersections: Intersection[]
}

function phaseColor(phaseIdx: number, elapsed: number, greenTimes: number[]): 'green' | 'yellow' | 'red' {
  const gt = greenTimes[0] ?? 30
  const ratio = elapsed / gt
  if (ratio > 0.85) return 'yellow'
  if (phaseIdx % 2 === 0) return 'green'
  return 'red'
}

export default function TrafficLightStatus({ intersections }: Props) {
  return (
    <div className="card animate-fade">
      <div className="card-header">
        <span className="card-title">🚦 Signal Status</span>
        <span className="badge badge-cyan">{intersections.length} nodes</span>
      </div>
      <div className="signal-list">
        {intersections.slice(0, 25).map(inx => {
          const color = phaseColor(inx.phase_idx, inx.phase_elapsed, inx.green_times)
          const gt    = (inx.green_times[0] ?? 30).toFixed(0)
          return (
            <div key={inx.id} className="signal-item">
              <div className={`signal-light ${color}`} />
              <span className="signal-id">{inx.id}</span>
              {inx.is_emergency && <span className="badge badge-red">EMG</span>}
              <span className="signal-time">{gt}s</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
