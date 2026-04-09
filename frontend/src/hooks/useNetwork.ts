import { useEffect, useState } from 'react'
import type { Network } from '../types'

export function useNetwork() {
  const [network, setNetwork] = useState<Network | null>(null)

  useEffect(() => {
    fetch('/api/network')
      .then(r => r.json())
      .then(setNetwork)
      .catch(() => {/* backend not ready yet */})
  }, [])

  return network
}
