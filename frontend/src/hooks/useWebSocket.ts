import { useEffect, useRef, useState, useCallback } from 'react'
import type { WSPayload } from '../types'

const WS_URL = import.meta.env.VITE_WS_URL ?? `ws://${window.location.hostname}:8000/ws`

export type ConnectionState = 'connecting' | 'open' | 'closed' | 'error'

export function useWebSocket() {
  const wsRef = useRef<WebSocket | null>(null)
  const [payload, setPayload]         = useState<WSPayload | null>(null)
  const [connState, setConnState]     = useState<ConnectionState>('connecting')
  const reconnectRef = useRef<ReturnType<typeof setTimeout>>()

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return
    const ws = new WebSocket(WS_URL)
    wsRef.current = ws

    ws.onopen = () => {
      setConnState('open')
    }

    ws.onmessage = (evt) => {
      try {
        const data: WSPayload = JSON.parse(evt.data)
        if (data.type === 'state') {
          setPayload(data)
        }
      } catch { /* ignore malformed frames */ }
    }

    ws.onerror = () => setConnState('error')

    ws.onclose = () => {
      setConnState('closed')
      // Auto-reconnect with back-off
      reconnectRef.current = setTimeout(connect, 2000)
    }
  }, [])

  useEffect(() => {
    connect()
    return () => {
      clearTimeout(reconnectRef.current)
      wsRef.current?.close()
    }
  }, [connect])

  const send = useCallback((msg: object) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(msg))
    }
  }, [])

  return { payload, connState, send }
}
