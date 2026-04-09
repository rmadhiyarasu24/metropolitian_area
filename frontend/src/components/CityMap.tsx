import React, { useMemo } from 'react'
import type { Network, WSPayload, CameraData } from '../types'

interface Props {
  network: Network | null
  payload: WSPayload | null
}

// Map lat/lon to SVG pixel coords
function project(
  lat: number, lon: number,
  minLat: number, maxLat: number,
  minLon: number, maxLon: number,
  W: number, H: number,
  padding = 40
): [number, number] {
  const usableW = W - padding * 2
  const usableH = H - padding * 2
  const x = padding + ((lon - minLon) / (maxLon - minLon || 1)) * usableW
  const y = padding + (1 - (lat - minLat) / (maxLat - minLat || 1)) * usableH
  return [x, y]
}

function congestionColor(level: string): string {
  switch (level) {
    case 'GRIDLOCK':  return '#7a1020'
    case 'CONGESTED': return '#4a2010'
    case 'MODERATE':  return '#1a3a60'
    default:          return '#0f2a48'
  }
}

function signalColor(phaseIdx: number, elapsed: number, greenTime: number): string {
  const ratio = elapsed / (greenTime || 30)
  if (ratio > 0.85) return '#ffb347'  // yellow – about to switch
  if (phaseIdx % 2 === 0) return '#39ff8e'  // green phase
  return '#ff4d6d'                           // red phase
}

function speedToColour(speed: number): string {
  if (speed < 0.5) return '#ff4d6d'
  if (speed < 5)   return '#ffb347'
  return '#00d4ff'
}

const W = 800, H = 600

export default function CityMap({ network, payload }: Props) {
  // Compute bounding box from network
  const bounds = useMemo(() => {
    if (!network || network.nodes.length === 0) return null
    const lats = network.nodes.map(n => n.lat)
    const lons = network.nodes.map(n => n.lon)
    return {
      minLat: Math.min(...lats),
      maxLat: Math.max(...lats),
      minLon: Math.min(...lons),
      maxLon: Math.max(...lons),
    }
  }, [network])

  if (!network || !bounds) {
    return (
      <svg viewBox={`0 0 ${W} ${H}`} className="city-svg">
        <text x={W / 2} y={H / 2} fill="#3a5070" textAnchor="middle" fontSize="14" fontFamily="'JetBrains Mono',monospace">
          Connecting to simulation…
        </text>
      </svg>
    )
  }

  const proj = (lat: number, lon: number) =>
    project(lat, lon, bounds.minLat, bounds.maxLat, bounds.minLon, bounds.maxLon, W, H)

  const nodePos: Record<string, [number, number]> = {}
  network.nodes.forEach(n => { nodePos[n.id] = proj(n.lat, n.lon) })

  // Camera data keyed by edge
  const cameraMap: Record<string, CameraData> = {}
  payload?.camera_data?.forEach(c => { cameraMap[c.edge_id] = c })

  // Intersection state keyed by id
  const ixMap: Record<string, { phase_idx: number; phase_elapsed: number; green_times: number[]; is_emergency: boolean }> = {}
  payload?.intersections?.forEach(i => { ixMap[i.id] = i })

  // Vehicle positions along edges (estimated from position ratio)
  const vehicles = payload?.vehicles ?? []

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="city-svg" aria-label="City traffic map">
      {/* Background grid glow */}
      <defs>
        <radialGradient id="mapGlow" cx="50%" cy="50%" r="50%">
          <stop offset="0%"   stopColor="#001428" stopOpacity="0.6" />
          <stop offset="100%" stopColor="#050c15" stopOpacity="1" />
        </radialGradient>
        <filter id="glow">
          <feGaussianBlur stdDeviation="2" result="blur" />
          <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
        <filter id="strongGlow">
          <feGaussianBlur stdDeviation="3" result="blur" />
          <feMerge><feMergeNode in="blur"/><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
      </defs>

      <rect width={W} height={H} fill="url(#mapGlow)" />

      {/* Road edges */}
      {network.edges.map(edge => {
        const from = nodePos[edge.from]
        const to   = nodePos[edge.to]
        if (!from || !to) return null
        const cam = cameraMap[edge.id]
        const color = congestionColor(cam?.congestion_level ?? 'FREE')
        return (
          <line
            key={edge.id}
            x1={from[0]} y1={from[1]}
            x2={to[0]}   y2={to[1]}
            stroke={color}
            strokeWidth={3}
            strokeLinecap="round"
          />
        )
      })}

      {/* Vehicles */}
      {vehicles.map(v => {
        const edge = network.edges.find(e => e.id === v.edge_id)
        if (!edge) return null
        const from = nodePos[edge.from]
        const to   = nodePos[edge.to]
        if (!from || !to) return null
        const ratio = Math.min(1, v.position / (edge.length || 1))
        const cx = from[0] + ratio * (to[0] - from[0])
        const cy = from[1] + ratio * (to[1] - from[1])
        const color = speedToColour(v.speed)
        return (
          <circle
            key={v.vid}
            cx={cx} cy={cy}
            r={2.5}
            fill={color}
            opacity={0.85}
            filter="url(#glow)"
          />
        )
      })}

      {/* Transit vehicles */}
      {payload?.transit_data?.map(t => {
        const [tx, ty] = proj(t.lat, t.lon)
        const color = t.line_type === 'metro' ? '#ffb347' : '#b84fff'
        return (
          <g key={t.vehicle_id} filter="url(#glow)">
            <rect
              x={tx - 5} y={ty - 3}
              width={10} height={6}
              rx={2} fill={color} opacity={0.9}
            />
            <text x={tx} y={ty + 10} fontSize="6" fill={color} textAnchor="middle" opacity={0.7}>
              {t.route_id}
            </text>
          </g>
        )
      })}

      {/* Rideshare demand zones */}
      {payload?.rideshare_data?.map(r => {
        const [rx, ry] = proj(r.lat, r.lon)
        const radius = 8 + r.pickup_demand * 2
        return (
          <circle
            key={r.zone_id}
            cx={rx} cy={ry}
            r={radius}
            fill="rgba(0,212,255,0.06)"
            stroke="rgba(0,212,255,0.3)"
            strokeWidth={0.5}
          />
        )
      })}

      {/* Intersection nodes */}
      {network.nodes.map(node => {
        const pos = nodePos[node.id]
        if (!pos) return null
        const ix = ixMap[node.id]
        const color = ix
          ? signalColor(ix.phase_idx, ix.phase_elapsed, ix.green_times[0] ?? 30)
          : '#1a3a60'
        const emergency = ix?.is_emergency
        return (
          <g key={node.id} filter={emergency ? 'url(#strongGlow)' : 'url(#glow)'}>
            <circle
              cx={pos[0]} cy={pos[1]}
              r={emergency ? 7 : 5}
              fill="#0d1b2e"
              stroke={emergency ? '#ff4d6d' : color}
              strokeWidth={emergency ? 2 : 1.5}
            />
            {emergency && (
              <text fontSize="6" x={pos[0]} y={pos[1] + 2} fill="#ff4d6d" textAnchor="middle">⚡</text>
            )}
          </g>
        )
      })}
    </svg>
  )
}
