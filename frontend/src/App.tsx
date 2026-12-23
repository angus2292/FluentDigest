import { useEffect, useState } from 'react'
import { ThemeToggle } from './ThemeToggle'
import { api, type Evaluation, type Meta, type Session } from './api/client'
import { ConfirmDialog } from './ConfirmDialog'
import { Dashboard } from './screens/Dashboard'
import { Feedback } from './screens/Feedback'
import { Practice } from './screens/Practice'

type View =
  | { name: 'home' }
  | { name: 'practice'; session: Session }
  | { name: 'feedback'; session: Session; evaluation: Evaluation }

export default function App() {
  const [view, setView] = useState<View>({ name: 'home' })
  const [meta, setMeta] = useState<Meta | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [confirmingQuit, setConfirmingQuit] = useState(false)

  const practising = view.name === 'practice'

  useEffect(() => {
    api.meta().then(setMeta, (e: Error) => setError(e.message))
  }, [])

  // Closing or reloading the tab mid-practice would silently drop the recordings.
  useEffect(() => {
    if (!practising) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [practising])

  async function openSession(id: number) {
    const detail = await api.getSession(id)
    if (detail.evaluation) {
      setView({ name: 'feedback', session: detail, evaluation: detail.evaluation })
    } else {
      setView({ name: 'practice', session: detail })
    }
  }

  // Home scrolls as a page; the practice screens fit the window, and feedback is wider.
  const layout =
    view.name === 'home' ? 'app app-wide' : view.name === 'feedback' ? 'app app-fit app-feedback' : 'app app-fit'

  return (
    <div className={layout}>
      <header className="topbar">
        {practising ? (
          <>
            <span className="brand">Summary practice</span>
            <div className="topbar-actions">
              <ThemeToggle />
              <button onClick={() => setConfirmingQuit(true)}>Quit practice</button>
            </div>
          </>
        ) : (
          <>
            <button className="brand" onClick={() => setView({ name: 'home' })}>
              Summary practice
            </button>
            <ThemeToggle />
          </>
        )}
      </header>

      {/* Only on the dashboard: practice screens need the height for their content. */}
      {meta?.fake_providers && view.name === 'home' && (
        <p className="banner">
          Fake-provider mode: the article, transcripts and scores are canned samples.
        </p>
      )}
      {error && <p className="error">{error}</p>}

      <main>
        {view.name === 'home' && meta && (
          <Dashboard
            meta={meta}
            onStarted={(session) => setView({ name: 'practice', session })}
            onOpen={openSession}
          />
        )}
        {view.name === 'practice' && (
          <Practice
            key={view.session.id}
            session={view.session}
            onEvaluated={(evaluation) => setView({ name: 'feedback', session: view.session, evaluation })}
          />
        )}
        {view.name === 'feedback' && (
          <Feedback
            session={view.session}
            evaluation={view.evaluation}
            onDone={() => setView({ name: 'home' })}
          />
        )}
      </main>

      <ConfirmDialog
        open={confirmingQuit}
        title="Quit this practice?"
        message="Your recordings have not been submitted and will be lost. The article stays in your history as not finished."
        cancelLabel="Keep practising"
        confirmLabel="Quit"
        onCancel={() => setConfirmingQuit(false)}
        onConfirm={() => {
          setConfirmingQuit(false)
          setView({ name: 'home' })
        }}
      />
    </div>
  )
}
