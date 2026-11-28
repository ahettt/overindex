import { useState } from 'react'
import { startAnalyze } from './api'

const EXAMPLES = ['Patagonia', 'A24', 'Oatly', 'Liquid Death']

export function InputScreen({ onStart }: { onStart: (runId: string) => void }) {
  const [brand, setBrand] = useState('')
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')

  async function go(value: string) {
    const v = value.trim()
    if (v.length < 2) {
      setErr('Enter a brand name.')
      return
    }
    setLoading(true)
    setErr('')
    try {
      onStart(await startAnalyze(v))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-[1080px] flex-col px-5 py-8 sm:px-8">
      <header className="flex items-center gap-2.5">
        <img src="/favicon.svg" alt="" className="h-7 w-7" />
        <span className="text-[15px] font-semibold tracking-tight text-text-hi">Overindex</span>
      </header>

      <main className="flex flex-1 flex-col justify-center py-14">
        <h1 className="serif max-w-3xl text-[52px] leading-[1.02] text-text-hi sm:text-[76px]">
          What does your audience actually like?
        </h1>
        <p className="mt-6 max-w-xl text-[17px] leading-relaxed text-text-dim">
          Type a brand. An AI agent queries Qloo's taste data across music, film, TV, books,
          podcasts and other brands, then writes up who the audience is and where to reach it.
        </p>

        <form
          className="mt-9 flex max-w-xl flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault()
            void go(brand)
          }}
        >
          <input
            autoFocus
            value={brand}
            onChange={(e) => setBrand(e.target.value)}
            placeholder="A brand, e.g. Allbirds"
            aria-label="Brand name"
            disabled={loading}
            className="focus-accent w-full rounded-full border border-border-strong bg-surface-1 px-5 py-3 text-[15px] text-text-hi placeholder:text-text-faint disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={loading}
            className="shrink-0 rounded-full bg-text-hi px-6 py-3 text-[15px] font-medium whitespace-nowrap text-white transition-colors hover:bg-black disabled:opacity-60"
          >
            {loading ? 'Starting…' : 'Analyze'}
          </button>
        </form>

        {err && (
          <p className="mt-3 max-w-xl text-sm text-err">
            {err} <span className="text-text-dim">The examples below open instantly.</span>
          </p>
        )}

        <div className="mt-8">
          <div className="mb-2.5 text-[13px] text-text-dim">Or open a finished example</div>
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.map((label) => (
              <button
                key={label}
                disabled={loading}
                onClick={() => {
                  setBrand(label)
                  void go(label)
                }}
                className="rounded-full border border-border-strong bg-surface-1 px-3.5 py-1.5 text-[14px] text-text-hi transition-colors hover:border-text-dim disabled:opacity-60"
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      </main>

      <footer className="border-t border-border pt-4 text-[13px] text-text-faint">
        Data from Qloo Taste AI. Examples open instantly; a new brand takes about 30 seconds.
      </footer>
    </div>
  )
}
