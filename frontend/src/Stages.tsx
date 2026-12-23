const STAGES = ['Read', 'Speak', 'Feedback'] as const
export type Stage = (typeof STAGES)[number]

/** Where the learner is in a practice: read the article, speak the answers, get feedback. */
export function Stages({ current }: { current: Stage }) {
  return (
    <ol className="stages" aria-label="Practice steps">
      {STAGES.map((stage) => (
        <li key={stage} aria-current={stage === current ? 'step' : undefined}>
          {stage}
        </li>
      ))}
    </ol>
  )
}
