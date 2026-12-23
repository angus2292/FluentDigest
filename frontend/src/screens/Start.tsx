import { useState } from 'react'
import { api, type Level, type Meta, type Session } from '../api/client'

const capitalise = (word: string) => word[0].toUpperCase() + word.slice(1)

export function Start({ meta, onStarted }: { meta: Meta; onStarted: (session: Session) => void }) {
  const [category, setCategory] = useState('')
  const [level, setLevel] = useState<Level>('medium')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function start() {
    setLoading(true)
    setError(null)
    try {
      onStarted(await api.createSession({ category: category || null, level }))
    } catch (e) {
      setError((e as Error).message)
      setLoading(false)
    }
  }

  return (
    <section className="start sheet">
      <div className="start-intro">
        <h1>New session</h1>
        <p>Read a short article, then summarise it aloud and answer three spoken questions from memory.</p>
      </div>
      <div className="start-form">
        <label>
          Topic
          <select value={category} onChange={(e) => setCategory(e.target.value)} disabled={loading}>
            <option value="">Surprise me</option>
            {meta.categories.map((c) => (
              <option key={c} value={c}>
                {capitalise(c)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Difficulty
          <select value={level} onChange={(e) => setLevel(e.target.value as Level)} disabled={loading}>
            {meta.levels.map((l) => (
              <option key={l} value={l}>
                {capitalise(l)}
              </option>
            ))}
          </select>
        </label>
        <button className="primary" onClick={start} disabled={loading}>
          {loading ? 'Finding an article…' : 'Start reading'}
        </button>
      </div>
      {error && <p className="error">{error}</p>}
    </section>
  )
}
