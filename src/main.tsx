import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  FlaskConical,
  RotateCcw,
  Upload,
  CalendarDays,
  RefreshCw,
  X,
} from 'lucide-react'
import { Charts } from './Charts'
import { Detail, Import } from './Dialogs'
import {
  type Claim,
  type Overview,
  type Scope,
  initial,
  number,
  money,
  months,
  rate,
} from './model'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/lora'
import './style.css'

function App() {
  const [scope, set] = useState(initial),
    [data, show] = useState<Overview>(),
    [version, reload] = useState(0)
  const [error, fail] = useState(false),
    [loading, load] = useState(true)
  const [record, inspect] = useState<Claim | null>(null),
    [lab, openLab] = useState(false)
  const notice = useRef<HTMLDivElement>(null)
  function choose(change: Partial<Scope>) {
    const revision = change.page ? (data?.batch?.revision ?? 'empty') : ''
    set((current) => ({ ...current, page: '1', revision, ...change }))
  }
  useEffect(() => {
    if (data?.reset) notice.current?.focus()
  }, [data])
  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({ ...scope, month: scope.month || '0' })
    load(true)
    fail(false)
    fetch('/api/overview?' + params, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw Error()
        return res.json()
      })
      .then((result) => {
        if (!controller.signal.aborted) show(result)
      })
      .catch(() => {
        if (!controller.signal.aborted) fail(true)
      })
      .finally(() => {
        if (!controller.signal.aborted) load(false)
      })
    return () => controller.abort()
  }, [scope, version])
  const totals = data?.totals
  const overlap = totals ? totals.high + totals.repeat - totals.flagged : 0
  return (
    <>
      <header>
        <div className="wrap between">
          <div className="brand">
            <svg viewBox="0 0 40 40" width="37" fill="currentColor" aria-hidden="true">
              <path d="M18 20C6 20 3 13 3 4c11 0 15 6 15 16ZM22 20c0-11 6-17 16-17 0 11-5 17-16 17ZM18 37C8 37 3 32 3 23c10 0 15 5 15 14Z" />
              <circle cx="29.5" cy="30" r="7.5" fill="#d1904e" />
            </svg>
            Juniper<span>Claim Explorer</span>
          </div>
          <span className="synthetic">
            <FlaskConical />
            Synthetic data
          </span>
        </div>
      </header>
      <main className="wrap">
        <div className="between title">
          <div>
            <p className="kicker">Annual review &nbsp; / &nbsp; 2025</p>
            <h1>Claims overview</h1>
          </div>
          <div className="controls">
            <button disabled={!data} onClick={() => openLab(true)} className="primary">
              <Upload />
              Import lab
            </button>
          </div>
        </div>
        {error ? (
          <div role="alert">
            Couldn’t load the cohort.{' '}
            <button onClick={() => reload((v) => v + 1)}>Try again</button>
          </div>
        ) : data && totals ? (
          <div aria-busy={loading}>
            <div className="filters">
              <CalendarDays />
              <select
                aria-label="Month"
                value={scope.month}
                onChange={(e) => choose({ month: e.target.value })}
              >
                <option value="">Full year</option>
                {months.map((m, i) => (
                  <option key={m} value={i + 1}>
                    {m} 2025
                  </option>
                ))}
              </select>
              <select
                value={scope.service}
                aria-label="Service"
                onChange={(e) => choose({ service: e.target.value })}
              >
                <option value="">All services</option>
                {data.services.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
              {scope.provider && (
                <button className="criterion" onClick={() => choose({ provider: '' })}>
                  {scope.provider}
                  <X />
                </button>
              )}
              <button className="reset" onClick={() => set(initial)}>
                <RotateCcw />
                Reset
              </button>
            </div>
            <div className="totals" aria-live="polite">
              {Object.entries({
                'Total claims': number(totals.count),
                'Allowed amount': money(totals.allowed, 0),
                'Flagged claims': number(totals.flagged),
                'Review rate': rate(totals).toFixed(2) + '%',
              }).map(([label, value]) => (
                <div key={label}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
            <Charts data={data} scope={scope} choose={choose} />
            <section className="card table">
              <div className="between">
                <div>
                  <h2>
                    Claim details <small>{number(data.matches)}</small>
                  </h2>
                  {overlap > 0 && (
                    <p className="hint overlap">
                      {overlap === 1
                        ? '1 claim matches both rules. It is counted once.'
                        : number(overlap) + ' claims match both rules. Each is counted once.'}
                    </p>
                  )}
                </div>
                <select
                  value={scope.rule}
                  aria-label="Review reason"
                  onChange={(e) => choose({ rule: e.target.value })}
                >
                  <option value="review">All flagged</option>
                  <option value="high">High amount ({number(totals.high)})</option>
                  <option value="repeat">Possible repeat ({number(totals.repeat)})</option>
                  <option value="both">Both rules ({number(overlap)})</option>
                  <option value="all">All claims</option>
                </select>
              </div>
              {data.reset && (
                <div className="refresh-note" role="status" tabIndex={-1} ref={notice}>
                  <RefreshCw size={17} aria-hidden="true" />
                  <p>
                    <strong>
                      {data.reset === 'import'
                        ? 'A new import changed the cohort.'
                        : 'That page is no longer available.'}
                    </strong>{' '}
                    Review restarted on page 1 with your filters.
                  </p>
                </div>
              )}
              <div className="row labels" aria-hidden="true">
                <span>Claim ID</span>
                <span>Service date</span>
                <span>Service</span>
                <span>Provider</span>
                <span>Allowed</span>
                <span>Review reason</span>
              </div>
              {data.results.map((row) => (
                <button
                  className="row item"
                  key={row.claim_id}
                  disabled={loading}
                  onClick={() => inspect(row)}
                >
                  <b>{row.claim_id}</b>
                  <span>{row.day}</span>
                  <span>{row.service}</span>
                  <span>{row.provider}</span>
                  <span>{money(row.allowed)}</span>
                  <span className="flags">
                    {row.high && <em>High amount</em>}
                    {row.repeat_of && <em className="match">Possible repeat</em>}
                    {!row.high && !row.repeat_of && '—'}
                  </span>
                  <ArrowUpRight />
                </button>
              ))}
              {!data.matches && (
                <p className="empty">No matching claims. Change the reason or reset the filters.</p>
              )}
              <div className="between pages">
                <span>
                  {data.matches
                    ? number((data.page - 1) * 8 + 1) +
                      '–' +
                      number(Math.min(data.matches, data.page * 8))
                    : '0'}{' '}
                  of {number(data.matches)}
                </span>
                <button
                  disabled={data.page === 1 || loading}
                  aria-label="Previous page"
                  onClick={() => choose({ page: String(data.page - 1) })}
                >
                  <ChevronLeft />
                </button>
                <button
                  disabled={data.matches <= data.page * 8 || loading}
                  aria-label="Next page"
                  onClick={() => choose({ page: String(data.page + 1) })}
                >
                  <ChevronRight />
                </button>
              </div>
            </section>
          </div>
        ) : (
          <p role="status">Loading claims…</p>
        )}
        <footer>All records are synthetic. Flags explain rule matches and require review.</footer>
      </main>
      {record && (
        <Detail
          row={record}
          close={() => inspect(null)}
          filter={() => {
            set({ ...initial, provider: record.provider, rule: 'all' })
            inspect(null)
            window.scrollTo(0, 0)
          }}
        />
      )}
      {lab && data && (
        <Import
          csrf={data.csrf}
          batch={data.batch}
          close={() => openLab(false)}
          refresh={() => choose({})}
        />
      )}
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
