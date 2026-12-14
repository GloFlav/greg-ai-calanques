export type Category = 'urgent' | 'action_jour' | 'suivi' | 'info'

export interface Item {
  title: string
  category: Category
  urgency_score: number
  description?: string
  action_needed?: string
  logement?: string
  assignee?: string
  source_ids: string[]
  item_hash?: string
  state?: 'open' | 'done'
}

export interface Forecast {
  arrivees_today: number
  arrivees_tomorrow?: number
  departs_today?: number
  menages_a_planifier: number
  paiements_en_attente: number
  meteo_today?: { temp_max: number; condition: string }
}

export interface SecurityReport {
  injection_signals: number
  secrets_redacted: number
  total_observations_scanned: number
  flagged_sources: string[]
}

export interface AnalysisResult {
  briefing: string
  items: Item[]
  security_report?: SecurityReport
  forecast?: Forecast
  generated_at?: string
}

export const CATEGORY_LABELS: Record<Category, string> = {
  urgent: 'A traiter maintenant',
  action_jour: 'Actions du jour',
  suivi: 'A suivre',
  info: 'Infos',
}

export const CATEGORY_COLORS: Record<Category, string> = {
  urgent: 'urgent',
  action_jour: 'action',
  suivi: 'suivi',
  info: 'info',
}

export const CATEGORY_ORDER: Category[] = ['urgent', 'action_jour', 'suivi', 'info']
