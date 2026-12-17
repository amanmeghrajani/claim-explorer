import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowRight, X, CheckCircle2, FileWarning, Files } from 'lucide-react'
import { type Batch, type Claim, type Overview, money, number } from './model'
function Dialog({
  title,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const box = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    box.current?.showModal()
  }, [])
  return (
    <dialog ref={box} onClose={close} aria-labelledby="dialog-title">
      <div className="between">
        <h2 id="dialog-title">{title}</h2>
        <button aria-label="Close" onClick={() => box.current?.close()}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  )
}
export function Detail({
  row,
  close,
  filter,
}: {
  row: Claim
  close: () => void
  filter: () => void
}) {
  return (
    <Dialog title={row.claim_id} close={close}>
      <p className="sub">
        {row.service} · {row.day}
      </p>
      <dl>
        {Object.entries({
          'Synthetic member': row.member,
          Provider: row.provider,
          Billed: money(row.billed),
          Allowed: money(row.allowed),
          'Service median': money(row.median),
        }).map(([name, value]) => (
          <div key={name} className="between">
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <h3>Review logic</h3>
      <div className="explain">
        <strong>{row.high ? 'High allowed amount' : 'Within amount rule'}</strong>
        <p>
          {money(row.allowed)} {row.high ? 'exceeds' : 'is at or below'} the {money(row.median * 3)}{' '}
          threshold. The threshold is three times the median for all {row.service.toLowerCase()}{' '}
          claims.
        </p>
        {row.repeat_of && (
          <>
            <strong>Possible repeat of {row.repeat_of}</strong>
            <p>Member, provider, service, date and allowed cents match the first claim by ID.</p>
          </>
        )}
      </div>
      <button className="primary" onClick={filter}>
        All claims for {row.provider}
        <ArrowRight />
      </button>
    </Dialog>
  )
}
export function Import({
  csrf,
  batch,
  close,
  refresh,
}: {
  csrf: string
  batch: Overview['batch']
  close: () => void
  refresh: () => void
}) {
  const [result, setResult] = useState<Batch | null>(null),
    [working, busy] = useState(false),
    [error, report] = useState(false)
  async function load(kind: string) {
    busy(true)
    report(false)
    setResult(null)
    try {
      const response = await fetch('/api/example/' + kind, {
        method: 'POST',
        headers: { 'X-CSRFToken': csrf },
      })
      if (!response.ok && response.status !== 422) throw Error()
      const batch: Batch = await response.json()
      setResult(batch)
      if (batch.inserted) refresh()
    } catch {
      report(true)
    } finally {
      busy(false)
    }
  }
  return (
    <Dialog title="Import lab" close={close}>
      <p className="sub">
        Try two synthetic CSV files. Each batch is accepted or rejected in full.
      </p>
      {batch && (
        <p className="sub">
          Last import · {number(batch.rows)} {batch.rows === 1 ? 'row' : 'rows'} ·{' '}
          <time dateTime={batch.imported_at}>
            {new Date(batch.imported_at).toLocaleString('en-US', {
              dateStyle: 'medium',
              timeStyle: 'short',
            })}
          </time>
        </p>
      )}
      <button className="file" disabled={working} onClick={() => load('invalid')}>
        <FileWarning />
        Check invalid sample <span>4 rows</span>
      </button>
      <button className="file" disabled={working} onClick={() => load('valid')}>
        <Files />
        Import valid sample <span>3 rows</span>
      </button>
      <div role="status">
        {working && <p>Validating and recalculating…</p>}
        {error && <p>Request failed. Reopen the lab and try again.</p>}
        {result && (
          <div className="explain">
            {result.inserted ? (
              <strong>
                <CheckCircle2 size={16} /> Imported {number(result.inserted)} claims. Review rules
                recalculated.
              </strong>
            ) : (
              <>
                <strong>Batch rejected · 0 rows added</strong>
                {result.errors.map((e) => (
                  <p key={e.line}>
                    {e.line ? 'Row ' + e.line + ' · ' : ''}
                    {e.reason}
                  </p>
                ))}
              </>
            )}
          </div>
        )}
      </div>
    </Dialog>
  )
}
