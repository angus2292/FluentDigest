import { useState } from 'react'
import type { Evaluation, Session } from '../api/client'
import { Answering } from './Answering'
import { Reading } from './Reading'

/** One practice run: reading, then answering, with the option to go back and re-read. */
export function Practice({
  session,
  onEvaluated,
}: {
  session: Session
  onEvaluated: (evaluation: Evaluation) => void
}) {
  const [stage, setStage] = useState<'reading' | 'answering'>('reading')
  const [answeringStarted, setAnsweringStarted] = useState(false)

  return (
    <>
      {stage === 'reading' && (
        <Reading
          session={session}
          returning={answeringStarted}
          onReady={() => {
            setAnsweringStarted(true)
            setStage('answering')
          }}
        />
      )}
      {/* Kept mounted while re-reading so the recordings are not lost. */}
      {answeringStarted && (
        <div className="fit-wrap" hidden={stage !== 'answering'}>
          <Answering session={session} onEvaluated={onEvaluated} onBack={() => setStage('reading')} />
        </div>
      )}
    </>
  )
}
