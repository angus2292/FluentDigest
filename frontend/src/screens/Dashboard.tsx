import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, type Meta, type Session, type SessionListItem } from '../api/client'
import { ConfirmDialog } from '../ConfirmDialog'
import { Start } from './Start'

const CRITERIA: [key: string, label: string][] = [
  ['accuracy', 'Accuracy'],
  ['coverage', 'Coverage'],
  ['concision', 'Concision'],
  ['own_words', 'Own words'],
  ['completeness', 'Completeness'],
]
const RECENT = 5
const PAGE_SIZE = 10

type Scored = SessionListItem & { overall_score: number }

const mean = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0)
const shortDate = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="stat">
      <dt>{label}</dt>
      <dd>
        <span className="stat-value">{value}</span>
        {note && <span className="stat-note">{note}</span>}
      </dd>
    </div>
  )
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

/** Overall score per finished session, oldest to newest, on a fixed 0-5 scale. */
function TrendChart({ sessions }: { sessions: Scored[] }) {
  const [ref, width] = useWidth()
  const [hovered, setHovered] = useState<number | null>(null)

  const height = 200
  const pad = { top: 16, right: 40, bottom: 28, left: 28 }
  const plotWidth = Math.max(0, width - pad.left - pad.right)
  const plotHeight = height - pad.top - pad.bottom
  const x = (i: number) =>
    pad.left + (sessions.length === 1 ? plotWidth / 2 : (i / (sessions.length - 1)) * plotWidth)
  const y = (score: number) => pad.top + ((5 - score) / 5) * plotHeight
  const last = sessions.length - 1

  function nearest(clientX: number, target: Element) {
    const offset = clientX - target.getBoundingClientRect().left
    let best = 0
    sessions.forEach((_, i) => {
      if (Math.abs(x(i) - offset) < Math.abs(x(best) - offset)) best = i
    })
    setHovered(best)
  }

  const active = hovered !== null ? sessions[hovered] : null

  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={`Overall score for ${sessions.length} finished sessions; the table below lists every value.`}
          onPointerMove={(event) => sessions.length > 0 && nearest(event.clientX, event.currentTarget)}
          onPointerLeave={() => setHovered(null)}
        >
          {[0, 1, 2, 3, 4, 5].map((tick) => (
            <g key={tick}>
              <line className="grid" x1={pad.left} x2={pad.left + plotWidth} y1={y(tick)} y2={y(tick)} />
              <text className="axis" x={pad.left - 10} y={y(tick)} textAnchor="end" dominantBaseline="middle">
                {tick}
              </text>
            </g>
          ))}
          {hovered !== null && (
            <line
              className="crosshair"
              x1={x(hovered)}
              x2={x(hovered)}
              y1={pad.top}
              y2={pad.top + plotHeight}
            />
          )}
          <polyline
            className="series-line"
            points={sessions.map((s, i) => `${x(i)},${y(s.overall_score)}`).join(' ')}
          />
          {sessions.map((s, i) => (
            <circle
              key={s.id}
              className="series-dot"
              cx={x(i)}
              cy={y(s.overall_score)}
              r={i === hovered ? 6 : 4}
            />
          ))}
          {sessions.length === 0 && (
            <text className="axis" x={pad.left + plotWidth / 2} y={y(2.5)} textAnchor="middle">
              Finish a session to see your score here.
            </text>
          )}
          {sessions.length > 0 && (
            <>
              <text
                className="value-label"
                x={x(last) + 10}
                y={y(sessions[last].overall_score)}
                dominantBaseline="middle"
              >
                {sessions[last].overall_score.toFixed(1)}
              </text>
              <text className="axis" x={x(0)} y={height - 6} textAnchor={last === 0 ? 'middle' : 'start'}>
                {shortDate(sessions[0].created_at)}
              </text>
              {last > 0 && (
                <text className="axis" x={x(last)} y={height - 6} textAnchor="end">
                  {shortDate(sessions[last].created_at)}
                </text>
              )}
            </>
          )}
        </svg>
      )}
      {active && hovered !== null && (
        <div
          className="tooltip"
          style={{
            left: Math.min(Math.max(x(hovered), 90), Math.max(90, width - 90)),
            top: y(active.overall_score),
          }}
        >
          <strong>{active.overall_score.toFixed(1)} / 5</strong>
          <span>{active.title}</span>
          <span>{shortDate(active.created_at)}</span>
        </div>
      )}
    </div>
  )
}

/** Average of each skill across finished sessions, on a 0-5 scale. */
function SkillBars({ sessions }: { sessions: Scored[] }) {
  const rows = CRITERIA.flatMap(([key, label]) => {
    const values = sessions.flatMap((s) =>
      s.criterion_scores?.[key] != null ? [s.criterion_scores[key]] : [],
    )
    return [{ key, label, value: mean(values) }]
  })
  return (
    <ul className="bars">
      {rows.map((row) => (
        <li key={row.key} title={`${row.label}: ${row.value.toFixed(1)} out of 5`}>
          <span className="bar-label">{row.label}</span>
          <span className="bar-track">
            <span className="bar" style={{ width: `${(row.value / 5) * 100}%` }} />
          </span>
          <span className="bar-value">{row.value.toFixed(1)}</span>
        </li>
      ))}
    </ul>
  )
}

export function Dashboard({
  meta,
  onStarted,
  onOpen,
}: {
  meta: Meta
  onStarted: (session: Session) => void
  onOpen: (id: number) => Promise<void>
}) {
  const [sessions, setSessions] = useState<SessionListItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(0)
  // What the user has asked to delete and must still confirm: one session, or everything.
  const [pendingDelete, setPendingDelete] = useState<SessionListItem | 'all' | null>(null)

  useEffect(() => {
    api.listSessions().then(setSessions, (e: Error) => setError(e.message))
  }, [])

  async function confirmDelete() {
    const target = pendingDelete
    setPendingDelete(null)
    if (!target) return
    try {
      await (target === 'all' ? api.deleteAllSessions() : api.deleteSession(target.id))
      setSessions(await api.listSessions())
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const start = <Start meta={meta} onStarted={onStarted} />

  if (!sessions)
    return (
      <div className="dashboard">
        {start}
        {error && <p className="error">{error}</p>}
      </div>
    )

  // Deleting can leave the current page past the end, so clamp it.
  const pageCount = Math.max(1, Math.ceil(sessions.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount - 1)
  const first = currentPage * PAGE_SIZE
  const visible = sessions.slice(first, first + PAGE_SIZE)

  // The API returns newest first; charts read oldest to newest.
  const scored = sessions.filter((s): s is Scored => s.overall_score != null).reverse()
  const scores = scored.map((s) => s.overall_score)
  const recent = scores.slice(-RECENT)
  const earlier = scores.slice(0, -RECENT)
  const change = earlier.length ? mean(recent) - mean(earlier) : null

  return (
    <div className="dashboard">
      {start}

      <>
        <dl className="stats">
          <Stat label="Sessions finished" value={String(scored.length)} />
          <Stat label="Average score" value={mean(scores).toFixed(1)} note="out of 5" />
          <Stat label="Best score" value={Math.max(0, ...scores).toFixed(1)} note="out of 5" />
          <Stat
            label={`Last ${Math.min(RECENT, scored.length) || RECENT} sessions`}
            value={mean(recent).toFixed(1)}
            note={
              change === null
                ? 'out of 5'
                : Math.abs(change) < 0.05
                  ? 'same as earlier sessions'
                  : `${change > 0 ? 'up' : 'down'} ${Math.abs(change).toFixed(1)} on earlier sessions`
            }
          />
        </dl>

        <div className="charts">
          <section className="panel">
            <h2>Overall score by session</h2>
            <p className="muted">One point per finished session, oldest to newest.</p>
            <TrendChart sessions={scored} />
          </section>

          <section className="panel">
            <h2>Average score by skill</h2>
            <p className="muted">Out of 5, across all finished sessions.</p>
            <SkillBars sessions={scored} />
          </section>
        </div>
      </>

      <section className="panel">
        <div className="panel-head">
          <h2>Past sessions</h2>
          {sessions.length > 0 && (
            <button className="link danger-link" onClick={() => setPendingDelete('all')}>
              Delete all history
            </button>
          )}
        </div>
        {error && <p className="error">{error}</p>}
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Article</th>
                <th className="num">Score</th>
                <th>
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {sessions.length === 0 && (
                <tr>
                  <td colSpan={4} className="muted">
                    No sessions yet. Start one above.
                  </td>
                </tr>
              )}
              {visible.map((s) => (
                <tr key={s.id}>
                  <td className="nowrap">{shortDate(s.created_at)}</td>
                  <td>
                    <button
                      className="link"
                      onClick={() => onOpen(s.id).catch((e: Error) => setError(e.message))}
                    >
                      {s.title}
                    </button>
                    <div className="muted">
                      {s.category[0].toUpperCase() + s.category.slice(1)}, {s.level}
                    </div>
                  </td>
                  <td className="num nowrap">
                    {s.overall_score != null ? (
                      s.overall_score.toFixed(1)
                    ) : (
                      <span className="muted">Not finished</span>
                    )}
                  </td>
                  <td className="num">
                    <button
                      className="link danger-link"
                      aria-label={`Delete session: ${s.title}, ${shortDate(s.created_at)}`}
                      onClick={() => setPendingDelete(s)}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {pageCount > 1 && (
          <nav className="pager" aria-label="Session pages">
            <span className="muted">
              {first + 1}–{first + visible.length} of {sessions.length}
            </span>
            <button disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>
              Previous
            </button>
            <span className="muted">
              Page {currentPage + 1} of {pageCount}
            </span>
            <button disabled={currentPage === pageCount - 1} onClick={() => setPage(currentPage + 1)}>
              Next
            </button>
          </nav>
        )}
      </section>

      <ConfirmDialog
        open={pendingDelete !== null}
        title={pendingDelete === 'all' ? 'Delete all history?' : 'Delete this session?'}
        message={
          pendingDelete === 'all'
            ? `This permanently deletes all ${sessions.length} sessions, with their articles, recordings, transcripts and scores. It cannot be undone.`
            : `This permanently deletes "${pendingDelete?.title ?? ''}" from ${pendingDelete ? shortDate(pendingDelete.created_at) : ''}, with its article, recordings, transcripts and scores. It cannot be undone.`
        }
        cancelLabel="Cancel"
        confirmLabel={pendingDelete === 'all' ? 'Delete everything' : 'Delete'}
        onCancel={() => setPendingDelete(null)}
        onConfirm={confirmDelete}
      />
    </div>
  )
}
