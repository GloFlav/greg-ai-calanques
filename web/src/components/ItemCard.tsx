import { useState } from 'react'
import type { Item } from '../types'
import { CATEGORY_COLORS } from '../types'
import { markDone, reopenItem } from '../api'

export function ItemCard({ item, onChange }: { item: Item; onChange: () => void }) {
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState(false)
  const color = CATEGORY_COLORS[item.category]

  const handleDone = async () => {
    if (!item.item_hash) return
    setBusy(true)
    try {
      await markDone(item.item_hash)
      onChange()
    } catch (e) {
      console.error(e)
    } finally {
      setBusy(false)
    }
  }

  const handleReopen = async () => {
    if (!item.item_hash) return
    setBusy(true)
    try {
      await reopenItem(item.item_hash)
      onChange()
    } catch (e) {
      console.error(e)
    } finally {
      setBusy(false)
    }
  }

  const draftMail = () => {
    const subject = encodeURIComponent(`Relance : ${item.title.slice(0, 60)}`)
    const body = encodeURIComponent(
      `Bonjour,\n\n${item.description || ''}\n\nAction demandee : ${item.action_needed || ''}\n\nCordialement,\nSabrina`,
    )
    window.open(`mailto:?subject=${subject}&body=${body}`)
  }

  return (
    <article
      className={`bg-white border border-ink-200 rounded-lg hover:border-ink-300 hover:shadow-sm transition-all ${
        item.state === 'done' ? 'opacity-55' : ''
      }`}
    >
      <div className="p-4">
        <div className="flex items-start gap-3 mb-2">
          <div className={`shrink-0 w-1 h-6 rounded bg-${color}-500 mt-0.5`} />
          <h4
            className={`text-sm font-semibold text-ink-900 flex-1 leading-snug ${
              item.state === 'done' ? 'line-through decoration-ink-300' : ''
            }`}
          >
            {item.title}
          </h4>
          <div className="flex items-center gap-2 shrink-0">
            {item.logement && (
              <span className="inline-flex items-center px-2 py-0.5 rounded bg-ink-100 text-ink-700 text-xs font-medium">
                {item.logement}
              </span>
            )}
            <span
              className={`inline-flex items-center justify-center min-w-[2rem] h-5 px-1.5 rounded bg-${color}-50 text-${color}-700 text-[11px] font-bold tabular-nums border border-${color}-100`}
            >
              {item.urgency_score}
            </span>
          </div>
        </div>

        {item.description && (
          <p className="text-sm text-ink-600 mb-3 leading-relaxed pl-4">{item.description}</p>
        )}

        {item.action_needed && (
          <div className="pl-4 mb-3">
            <div className={`bg-ink-50 border-l-2 border-${color}-500 px-3 py-2 rounded-r-md`}>
              <div className="text-[10px] font-bold text-ink-500 uppercase tracking-wider mb-0.5">
                A faire
              </div>
              <div className="text-sm text-ink-900 leading-relaxed">{item.action_needed}</div>
            </div>
          </div>
        )}

        {item.assignee && (
          <div className="pl-4 text-xs text-ink-500 mb-3">
            <span className="font-medium text-ink-700">A contacter :</span> {item.assignee}
          </div>
        )}

        <div className="pl-4 flex items-center gap-2 pt-2 border-t border-ink-100 flex-wrap">
          {item.state === 'done' ? (
            <>
              <span className="text-xs text-ink-500 font-medium">Marque fait</span>
              <button
                onClick={handleReopen}
                disabled={busy}
                className="text-xs text-greg-600 hover:text-greg-700 font-medium disabled:opacity-50"
              >
                Rouvrir
              </button>
            </>
          ) : (
            <>
              <button
                onClick={handleDone}
                disabled={busy || !item.item_hash}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-white text-ink-700 hover:bg-ink-50 border border-ink-200 font-medium disabled:opacity-50"
              >
                <span className="text-greg-600">✓</span> Marquer fait
              </button>
              <button
                onClick={draftMail}
                className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-greg-600 text-white hover:bg-greg-700 font-medium"
              >
                Generer relance →
              </button>
            </>
          )}

          <button
            onClick={() => setOpen((v) => !v)}
            className="ml-auto text-xs text-ink-400 hover:text-ink-700 font-medium flex items-center gap-1"
          >
            <span className={`inline-block transition-transform ${open ? 'rotate-90' : ''}`}>›</span>
            Sources ({item.source_ids.length})
          </button>
        </div>

        {open && (
          <ul className="pl-6 mt-3 text-xs text-ink-500 space-y-1">
            {item.source_ids.map((sid) => (
              <li key={sid} className="font-mono">{sid}</li>
            ))}
          </ul>
        )}
      </div>
    </article>
  )
}
