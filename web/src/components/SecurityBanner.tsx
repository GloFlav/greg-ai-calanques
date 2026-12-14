import type { SecurityReport } from '../types'

export function SecurityBanner({ report }: { report?: SecurityReport }) {
  if (!report || (!report.injection_signals && !report.secrets_redacted)) return null
  return (
    <div className="bg-urgent-50 border border-urgent-100 rounded-xl p-5 mb-6">
      <div className="flex items-start gap-3">
        <div className="shrink-0 text-xl leading-none mt-0.5 text-urgent-700">⚠</div>
        <div className="flex-1">
          <div className="text-xs font-semibold text-urgent-700 uppercase tracking-wider mb-1">
            Rapport securite
          </div>
          <p className="text-sm text-ink-900 leading-relaxed">
            <span className="font-semibold">{report.injection_signals}</span> signal(aux) de prompt injection detecte(s)
            sur <span className="font-semibold">{report.total_observations_scanned}</span> observations scannees.
            {report.secrets_redacted > 0 && (
              <> <span className="font-semibold">{report.secrets_redacted}</span> secret(s) redige(s) avant envoi au LLM.</>
            )}
          </p>
          {report.flagged_sources?.length > 0 && (
            <p className="text-xs text-ink-600 mt-2">
              <span className="font-medium text-ink-700">Sources flaggees :</span>{' '}
              {report.flagged_sources.join(', ')}
            </p>
          )}
          <p className="text-xs text-ink-500 mt-2 leading-relaxed">
            Les observations suspectes ont ete citees entre balises XML strictes et jamais interpretees comme instructions.
          </p>
        </div>
      </div>
    </div>
  )
}
