import type { Item, Category } from '../types'
import { CATEGORY_LABELS } from '../types'
import { ItemCard } from './ItemCard'

export function Section({ category, items, onChange }: { category: Category; items: Item[]; onChange: () => void }) {
  if (items.length === 0) return null
  return (
    <section className="mb-10">
      <div className="flex items-baseline gap-3 mb-4">
        <h3 className="text-sm font-bold text-ink-900 uppercase tracking-wider">{CATEGORY_LABELS[category]}</h3>
        <span className="inline-flex items-center justify-center min-w-[1.25rem] h-5 px-1.5 rounded bg-ink-100 text-ink-700 text-xs font-bold tabular-nums">
          {items.length}
        </span>
      </div>
      <div className="space-y-2">
        {items
          .slice()
          .sort((a, b) => b.urgency_score - a.urgency_score)
          .map((item, idx) => (
            <ItemCard key={item.item_hash || `${category}-${idx}`} item={item} onChange={onChange} />
          ))}
      </div>
    </section>
  )
}
