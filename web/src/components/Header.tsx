export function Header({ generatedAt }: { generatedAt?: string }) {
  return (
    <header className="bg-white border-b border-ink-200 sticky top-0 z-10 backdrop-blur bg-white/95">
      <div className="max-w-5xl mx-auto px-6 py-4 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <span className="greg-logo">G</span>
          <h1 className="text-base font-bold text-ink-900 tracking-tight">Greg AI</h1>
          {generatedAt && (
            <span className="text-xs text-ink-400 font-medium ml-3 hidden md:inline">
              {generatedAt}
            </span>
          )}
        </div>
        <nav className="hidden md:flex items-center gap-6 text-sm text-ink-500">
          <span className="text-ink-900 font-medium">Dashboard</span>
          <span className="hover:text-ink-900 cursor-pointer">Taches</span>
          <span className="hover:text-ink-900 cursor-pointer">Equipe</span>
          <span className="hover:text-ink-900 cursor-pointer">Reglages</span>
        </nav>
      </div>
    </header>
  )
}
