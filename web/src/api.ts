import type { AnalysisResult } from './types'

const API_BASE = import.meta.env.VITE_API_BASE || ''

export async function fetchAnalysis(): Promise<AnalysisResult> {
  const res = await fetch(`${API_BASE}/api/analysis`, {
    credentials: 'include',
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function markDone(itemHash: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/items/${itemHash}/done`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      'x-greg-csrf': getCookie('greg_csrf') || '',
    },
    credentials: 'include',
    body: JSON.stringify({}),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

export async function reopenItem(itemHash: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/items/${itemHash}/reopen`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      'x-greg-csrf': getCookie('greg_csrf') || '',
    },
    credentials: 'include',
    body: JSON.stringify({}),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

function getCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp('(^| )' + name + '=([^;]+)'))
  return match ? decodeURIComponent(match[2]) : null
}
