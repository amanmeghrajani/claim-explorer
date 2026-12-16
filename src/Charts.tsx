import { useState } from 'react'
import { type Overview, type Scope, type Choose, months, number, rate } from './model'
export function Charts({ data, scope, choose }: { data: Overview; scope: Scope; choose: Choose }) {
  const [percent, showPercent] = useState(true)
  const values = months.map((_, i) => {
    const row = data.trend.find((t) => t.month === i + 1)
    return row ? (percent ? rate(row) : row.count) : 0
  })
  const top = Math.max(...values, 1)
  const breakdown = data.breakdown.slice().sort((a, b) => b.flagged - a.flagged)
  const most = Math.max(...breakdown.map((row) => row.flagged), 1)
  return (
    <div className="charts">
      <section className="card trends">
        <div className="between">
          <h2>Monthly trend</h2>
          <div className="toggle" role="group" aria-label="Monthly measure">
            <button aria-pressed={percent} onClick={() => showPercent(true)}>
              Review rate
            </button>
            <button aria-pressed={!percent} onClick={() => showPercent(false)}>
              Volume
            </button>
          </div>
        </div>
        <p className="hint">{scope.service || 'All services'} · 2025</p>
        <div className="plot" role="group" aria-label="Select a month">
          {months.map((name, i) => {
            const key = String(i + 1),
              active = scope.month === key
            const label = percent ? values[i].toFixed(1) + '%' : number(values[i])
            return (
              <button
                className={scope.month && !active ? 'faded' : ''}
                aria-pressed={active}
                aria-label={label + ' ' + name}
                key={key}
                onClick={() => choose({ month: active ? '' : key })}
              >
                <div className="space">
                  <div className="column" style={{ height: (values[i] / top) * 86 + '%' }}>
                    <span>{label}</span>
                  </div>
                </div>
                <strong>{name}</strong>
              </button>
            )
          })}
        </div>
      </section>
      <section className="card breakdown">
        <h2>Flagged by service</h2>
        <p className="hint">{months[Number(scope.month) - 1] || 'Full year'} · Select to filter</p>
        <div className="services">
          {breakdown.map((row) => (
            <button
              key={row.service}
              aria-pressed={row.service === scope.service}
              onClick={() => choose({ service: row.service === scope.service ? '' : row.service })}
            >
              <span>{row.service}</span>
              <i>
                <i style={{ width: (row.flagged / most) * 100 + '%' }} />
              </i>
              <b>{number(row.flagged)}</b>
            </button>
          ))}
        </div>
      </section>
    </div>
  )
}
