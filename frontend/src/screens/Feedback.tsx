import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { api, type Evaluation, type ItemEvaluation, type Session } from '../api/client'
import { Stages } from '../Stages'
import { ArticleView } from './Reading'

const LABELS: Record<string, string> = {
  accuracy: 'Accuracy',
  coverage: 'Coverage',
  concision: 'Concision',
  own_words: 'Own words',
  completeness: 'Completeness',
}

const itemScore = (result: ItemEvaluation) => {
  const scores = Object.values(result.scores)
  return scores.reduce((a, b) => a + b, 0) / scores.length
}

function Scores({ scores }: { scores: ItemEvaluation['scores'] }) {
  return (
    <dl className="scores">
      {Object.entries(scores).map(([criterion, score]) => (
        <div key={criterion}>
          <dt>{LABELS[criterion] ?? criterion}</dt>
          <dd>
            <span className="pips" aria-hidden="true">
              {[1, 2, 3, 4, 5].map((pip) => (
                <span key={pip} className={pip <= score ? 'pip pip-on' : 'pip'} />
              ))}
            </span>
            <span>{score} of 5</span>
          </dd>
        </div>
      ))}
    </dl>
  )
}

/** Advice arrives as one point per line; a single line is shown as a paragraph. */
function Advice({ text }: { text: string }) {
  const points = text
    .split('\n')
    .map((point) => point.trim())
    .filter(Boolean)
  if (points.length <= 1) return <p>{text}</p>
  return (
    <ul className="advice">
      {points.map((point, index) => (
        <li key={index}>{point}</li>
      ))}
    </ul>
  )
}

/**
 * One section of feedback. The learner's own words and scores come first, then the
 * agent's two parts: a demonstration of a good answer, and advice.
 */
function Answer({
  title,
  prompt,
  result,
  audioUrl,
  demonstrationTitle,
  children,
}: {
  title: string
  prompt: string
  result: ItemEvaluation
  audioUrl: string
  demonstrationTitle: string
  children: ReactNode
}) {
  return (
    <>
      <h2>{title}</h2>
      <p className="prompt">{prompt}</p>
      <div className="verdict">
        <section>
          <h3>What you said</h3>
          {/* preload="none" so opening feedback does not download all four recordings. */}
          <audio className="playback" controls preload="none" src={audioUrl} />
          {result.transcript ? (
            <>
              <blockquote>{result.transcript}</blockquote>
              <p className="muted">
                Listen while you read: the transcript can miss words or tidy up what you said,
                and the advice only sees the transcript.
              </p>
            </>
          ) : (
            <p className="muted">No speech was detected.</p>
          )}
        </section>
        <Scores scores={result.scores} />
      </div>
      <div className="agent-parts">
        <section>
          <h3>{demonstrationTitle}</h3>
          {children}
        </section>
        <section>
          <h3>Advice</h3>
          <Advice text={result.advice} />
        </section>
      </div>
    </>
  )
}

export function Feedback({
  session,
  evaluation,
  onDone,
}: {
  session: Session
  evaluation: Evaluation
  onDone: () => void
}) {
  // The article is listed first, but feedback opens on the summary.
  const [selected, setSelected] = useState(1)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])

  const views: { name: string; score: number | null; content: ReactNode }[] = [
    { name: 'The article', score: null, content: <ArticleView article={session.article} heading="h2" /> },
    {
      name: 'Summary',
      score: itemScore(evaluation.summary),
      content: (
        <Answer
          title="Summary"
          prompt="Retell the article in your own words."
          result={evaluation.summary}
          audioUrl={api.answerAudioUrl(session.id, 'summary')}
          demonstrationTitle={evaluation.model_summary ? 'A good summary' : 'What a good summary covers'}
        >
          {evaluation.model_summary ? (
            <p className="demonstration">{evaluation.model_summary}</p>
          ) : (
            // Articles made before model summaries existed only have key points.
            <ul className="key-points">
              {evaluation.key_points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          )}
        </Answer>
      ),
    },
    ...evaluation.questions.map((result, index) => ({
      name: `Question ${result.item}`,
      score: itemScore(result),
      content: (
        <Answer
          title={`Question ${result.item}`}
          prompt={session.questions[index].text}
          result={result}
          audioUrl={api.answerAudioUrl(session.id, result.item)}
          demonstrationTitle="A good answer"
        >
          {/* Older questions have no demonstration, only a note on what a good answer contains. */}
          <p className={result.model_answer ? 'demonstration' : undefined}>
            {result.model_answer ?? result.expected_answer}
          </p>
        </Answer>
      ),
    })),
  ]

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key]
    if (!step) return
    event.preventDefault()
    const next = (selected + step + views.length) % views.length
    setSelected(next)
    tabs.current[next]?.focus()
  }

  return (
    <section className="sheet">
      <Stages current="Feedback" />
      <div className="sheet-body feedback-body">
        <h1>{session.article.title}</h1>

        <div className="results">
          <div className="slip">
            <p className="overall">
              <strong>{evaluation.overall_score.toFixed(1)}</strong> out of 5 overall
            </p>
            <p className="overall-advice">{evaluation.overall_advice}</p>
            <div className="slip-tabs" role="tablist" aria-label="Your answers" onKeyDown={onKeyDown}>
              {views.map((view, index) => (
                <button
                  key={view.name}
                  ref={(element) => {
                    tabs.current[index] = element
                  }}
                  role="tab"
                  id={`feedback-tab-${index}`}
                  aria-selected={index === selected}
                  aria-controls="feedback-panel"
                  tabIndex={index === selected ? 0 : -1}
                  onClick={() => setSelected(index)}
                >
                  <span>{view.name}</span>
                  {view.score !== null && (
                    <span className="slip-score" aria-label={`${view.score.toFixed(1)} out of 5`}>
                      {view.score.toFixed(1)}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>

          <div
            className="answer"
            role="tabpanel"
            id="feedback-panel"
            aria-labelledby={`feedback-tab-${selected}`}
            tabIndex={0}
          >
            {views[selected].content}
          </div>
        </div>
      </div>

      <div className="sheet-foot">
        <button className="primary" onClick={onDone}>
          Back to dashboard
        </button>
      </div>
    </section>
  )
}
