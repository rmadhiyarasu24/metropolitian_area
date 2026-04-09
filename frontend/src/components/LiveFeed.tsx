import React from 'react'
import type { TransitVehicle, RideshareZone } from '../types'

interface Props {
  transit: TransitVehicle[]
  rideshare: RideshareZone[]
}

function occupancyBadge(occ: number): string {
  if (occ > 0.85) return 'badge-red'
  if (occ > 0.5)  return 'badge-amber'
  return 'badge-green'
}

function delayBadge(delay: number): string {
  if (delay > 120) return 'badge-red'
  if (delay > 30)  return 'badge-amber'
  return 'badge-green'
}

export default function LiveFeed({ transit, rideshare }: Props) {
  return (
    <>
      {/* Transit */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">🚌 Transit Vehicles</span>
          <span className="badge badge-purple">{transit.length}</span>
        </div>
        <div className="feed-list">
          {transit.map(t => (
            <div key={t.vehicle_id} className="feed-item">
              <span className="feed-icon">{t.line_type === 'metro' ? '🚇' : '🚌'}</span>
              <span className="feed-label">{t.vehicle_id} ({t.route_id})</span>
              <span className={`badge ${occupancyBadge(t.occupancy)}`}>{(t.occupancy * 100).toFixed(0)}%</span>
              <span className={`badge ${delayBadge(t.delay_s)}`}>{t.delay_s > 0 ? `+${t.delay_s.toFixed(0)}s` : 'ON TIME'}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Rideshare */}
      <div className="card animate-fade">
        <div className="card-header">
          <span className="card-title">🚖 Rideshare Zones</span>
          <span className="badge badge-cyan">{rideshare.length} zones</span>
        </div>
        <div className="feed-list">
          {rideshare.map(r => (
            <div key={r.zone_id} className="feed-item">
              <span className="feed-icon">📍</span>
              <span className="feed-label">{r.zone_id}</span>
              <span className="feed-value" style={{ color: 'var(--cyan)' }}>{r.pickup_demand.toFixed(1)}/min</span>
              <span className={`badge ${r.surge_factor > 2 ? 'badge-red' : r.surge_factor > 1.3 ? 'badge-amber' : 'badge-green'}`}>
                {r.surge_factor.toFixed(1)}×
              </span>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
