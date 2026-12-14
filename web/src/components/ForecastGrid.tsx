import type { Forecast } from '../types'

export function ForecastGrid({ forecast }: { forecast?: Forecast }) {
  if (!forecast) return null
  return (
    <section className="mb-10 grid grid-cols-1 md:grid-cols-4 gap-3">
      <Card label="Arrivees aujourd'hui" value={String(forecast.arrivees_today)} sub={forecast.arrivees_tomorrow ? `${forecast.arrivees_tomorrow} prevues demain` : undefined} />
      <Card label="Menages a planifier" value={String(forecast.menages_a_planifier)} sub={forecast.departs_today ? `apres ${forecast.departs_today} departs` : undefined} />
      <Card
        label="Paiements en attente"
        value={String(forecast.paiements_en_attente)}
        sub="a relancer"
        valueClass={forecast.paiements_en_attente > 0 ? 'text-urgent-700' : 'text-ink-900'}
      />
      <Card
        label="Meteo"
        value={forecast.meteo_today ? `${forecast.meteo_today.temp_max}°` : '—'}
        sub={forecast.meteo_today?.condition}
      />
    </section>
  )
}

function Card({ label, value, sub, valueClass = 'text-ink-900' }: { label: string; value: string; sub?: string; valueClass?: string }) {
  return (
    <div className="bg-white border border-ink-200 rounded-lg p-4 shadow-sm hover:shadow-md transition">
      <div className="text-xs font-semibold text-ink-500 uppercase tracking-wider mb-1">{label}</div>
      <div className={`text-2xl font-bold ${valueClass}`}>{value}</div>
      {sub && <div className="text-xs text-ink-500 mt-1 capitalize">{sub}</div>}
    </div>
  )
}
