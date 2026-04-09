// Shared types matching the backend SimSnapshot serialisation

export interface Vehicle {
  vid: string
  edge_id: string
  position: number
  speed: number
  waiting: number
}

export interface Intersection {
  id: string
  lat: number
  lon: number
  phase_idx: number
  phase_elapsed: number
  green_times: number[]
  is_emergency: boolean
}

export interface CameraData {
  edge_id: string
  density: number
  mean_speed_kmh: number
  congestion_level: 'FREE' | 'MODERATE' | 'CONGESTED' | 'GRIDLOCK'
}

export interface TransitVehicle {
  vehicle_id: string
  route_id: string
  line_type: 'bus' | 'metro'
  lat: number
  lon: number
  occupancy: number
  delay_s: number
}

export interface RideshareZone {
  zone_id: string
  lat: number
  lon: number
  pickup_demand: number
  surge_factor: number
}

export interface Metrics {
  timestep?: number
  avg_wait_s?: number
  congestion_pct?: number
  delta_emissions_g?: number
  throughput?: number
  transit_delay_s?: number
  sim_step?: number
  ep_reward?: number
}

export interface WSPayload {
  type: 'state' | 'ping'
  step: number
  sim_second: number
  avg_wait: number
  total_emissions: number
  throughput: number
  episode_done: boolean
  vehicles: Vehicle[]
  intersections: Intersection[]
  camera_data: CameraData[]
  transit_data: TransitVehicle[]
  rideshare_data: RideshareZone[]
  metrics: Metrics
}

export interface NetworkNode {
  id: string
  lat: number
  lon: number
}

export interface NetworkEdge {
  id: string
  from: string
  to: string
  length: number
}

export interface Network {
  nodes: NetworkNode[]
  edges: NetworkEdge[]
}
