import { useCallback, useEffect, useState } from 'react'
import { fetchAnalysis } from './api'
import type { AnalysisResult, Category } from './types'
import { CATEGORY_ORDER } from './types'
import { Header } from './components/Header'
import { SecurityBanner } from './components/SecurityBanner'
import { ForecastGrid } from './components/ForecastGrid'
import { Section } from './components/Section'

function App() {
  const [data, setData] = useState<AnalysisResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(() => {
    setLoading(true)
    setError(null)
    fetchAnalysis()
      .then((d) => setData(d))
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const grouped: Record<Category, typeof data extends null ? never : AnalysisResult['items']> = {
    urgent: [],
    action_jour: [],
    suivi: [],
    info: [],
  }
  if (data) {
    for (const item of data.items) {
      grouped[item.category].push(item)
    }
  }

  return (
    <div className="min-h-screen antialiased text-ink-900">
      <Header generatedAt={data?.generated_at} />

      <main className="max-w-5xl mx-auto px-6 py-10">
        <div className="mb-8">
          <div className="flex items-baseline gap-3 mb-1">
            <h2 className="text-3xl font-bold tracking-tight text-ink-900">Point du matin</h2>
          </div>
          <p className="text-ink-500 text-sm">
            Calanques &amp; Co · {data ? data.items.length : '…'} items a traiter aujourd'hui
          </p>
        </div>

        {loading && (
          <div className="bg-white border border-ink-200 rounded-xl p-6 mb-6 text-sm text-ink-500">
            Chargement…
          </div>
        )}

        {error && (
          <div className="bg-urgent-50 border border-urgent-100 rounded-xl p-5 mb-6 text-sm text-urgent-900">
            Erreur de chargement : {error}
          </div>
        )}

        {data && (
          <>
            {data.briefing && (
              <div className="bg-ink-50 border border-ink-200 rounded-xl p-5 mb-6">
                <div className="flex items-start gap-3">
                  <div className="shrink-0 text-xl leading-none mt-0.5">☀</div>
                  <div>
                    <div className="text-xs font-semibold text-ink-500 uppercase tracking-wider mb-1">
                      Synthese
                    </div>
                    <p className="text-sm text-ink-900 leading-relaxed">{data.briefing}</p>
                  </div>
                </div>
              </div>
            )}

            <SecurityBanner report={data.security_report} />

            <ForecastGrid forecast={data.forecast} />

            {CATEGORY_ORDER.map((cat) => (
              <Section key={cat} category={cat} items={grouped[cat]} onChange={load} />
            ))}
          </>
        )}
      </main>
    </div>
  )
}

export default App
