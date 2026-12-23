import { useEffect, useRef, useState } from 'react'
import { api, ITEMS, type Answer, type Evaluation, type Item, type Session } from '../api/client'
import { Stages } from '../Stages'

type Activity = { item: Item; kind: 'speaking' | 'recording' | 'playing' }
type Take = { blob: Blob; url: string; seconds: number; levels: number[] }

// Safari records mp4; Chrome and Firefox record webm or ogg.
const MIME_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']
// How fast questions are read aloud; 1 is the voice's normal speed.
const SPEEDS = [
  { label: 'Slow', rate: 0.75 },
  { label: 'Normal', rate: 0.95 },
  { label: 'Fast', rate: 1.2 },
] as const
const DEFAULT_RATE = 0.95

function savedRate(): number {
  try {
    const saved = Number(localStorage.getItem('questionRate'))
    return SPEEDS.some((speed) => speed.rate === saved) ? saved : DEFAULT_RATE
  } catch {
    return DEFAULT_RATE
  }
}

const BARS = 48
const SAMPLE_MS = 80

function pickMimeType(): string | undefined {
  return MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type))
}

function formatSeconds(total: number): string {
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

/** Squeeze a whole recording's loudness samples into a fixed number of bars. */
function summariseLevels(levels: number[]): number[] {
  if (levels.length <= BARS) return levels
  return Array.from({ length: BARS }, (_, i) => {
    const bucket = levels.slice(
      Math.floor((i * levels.length) / BARS),
      Math.floor(((i + 1) * levels.length) / BARS),
    )
    return Math.max(...bucket)
  })
}

function Waveform({ levels, live }: { levels: number[]; live: boolean }) {
  return (
    <div className={live ? 'wave wave-live' : 'wave'} aria-hidden="true">
      {levels.map((level, i) => (
        // Square root lifts quiet speech so it is still visible.
        <span key={i} style={{ height: `${Math.max(6, Math.sqrt(level) * 100)}%` }} />
      ))}
    </div>
  )
}

export function Answering({
  session,
  onEvaluated,
  onBack,
}: {
  session: Session
  onEvaluated: (evaluation: Evaluation) => void
  onBack: () => void
}) {
  const [takes, setTakes] = useState<Partial<Record<Item, Take>>>({})
  const [activity, setActivity] = useState<Activity | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [liveLevels, setLiveLevels] = useState<number[]>([])
  const [progress, setProgress] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [rate, setRate] = useState(savedRate)
  // Answers whose transcript looks much shorter than the recording, with what was heard.
  const [flagged, setFlagged] = useState<Partial<Record<Item, string>>>({})

  // The take each item was last uploaded with, so "Submit anyway" does not re-upload.
  const uploaded = useRef<Partial<Record<Item, { blob: Blob; answer: Answer }>>>({})

  const recorder = useRef<MediaRecorder | null>(null)
  const stopMeter = useRef<(() => void) | null>(null)
  const player = useRef<HTMLAudioElement | null>(null)
  const takesRef = useRef(takes)
  useEffect(() => {
    takesRef.current = takes
  }, [takes])

  /** Stop whatever is speaking, recording or playing, so only one section is ever active. */
  function stopActivity() {
    window.speechSynthesis?.cancel()
    if (recorder.current?.state === 'recording') recorder.current.stop()
    player.current?.pause()
    player.current = null
    setActivity(null)
  }

  useEffect(() => {
    return () => {
      window.speechSynthesis?.cancel()
      stopMeter.current?.()
      if (recorder.current?.state === 'recording') {
        recorder.current.ondataavailable = null
        recorder.current.onstop = null
        recorder.current.stream.getTracks().forEach((track) => track.stop())
      }
      player.current?.pause()
      Object.values(takesRef.current).forEach((take) => URL.revokeObjectURL(take.url))
    }
  }, [])

  useEffect(() => {
    if (activity?.kind !== 'recording') return
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [activity])

  function hearQuestion(item: Item) {
    const wasSpeaking = activity?.item === item && activity.kind === 'speaking'
    stopActivity()
    if (wasSpeaking) return
    if (!('speechSynthesis' in window)) {
      setError('This browser cannot read text aloud.')
      return
    }
    const question = session.questions.find((q) => String(q.position) === item)
    if (!question) return
    const utterance = new SpeechSynthesisUtterance(question.text)
    utterance.lang = 'en-US'
    utterance.rate = rate
    const done = () => setActivity((a) => (a?.item === item && a.kind === 'speaking' ? null : a))
    utterance.onend = done
    utterance.onerror = done
    setActivity({ item, kind: 'speaking' })
    window.speechSynthesis.speak(utterance)
  }

  function chooseRate(next: number) {
    // A question being read keeps its old speed, so stop it; the next press uses the new one.
    if (activity?.kind === 'speaking') stopActivity()
    setRate(next)
    try {
      localStorage.setItem('questionRate', String(next))
    } catch {
      // Private browsing may block storage; the choice then lasts until reload.
    }
  }

  /** Sample the microphone's loudness while recording, for the live waveform. */
  function startMeter(stream: MediaStream): number[] {
    const levels: number[] = []
    // Older Safari only has the prefixed constructor.
    const AudioContextClass =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    const context = new AudioContextClass()
    // Safari starts a context suspended until it is resumed from a user action.
    void context.resume()
    const analyser = context.createAnalyser()
    analyser.fftSize = 1024
    context.createMediaStreamSource(stream).connect(analyser)
    const samples = new Uint8Array(analyser.fftSize)
    const timer = setInterval(() => {
      analyser.getByteTimeDomainData(samples)
      let peak = 0
      for (const sample of samples) peak = Math.max(peak, Math.abs(sample - 128) / 128)
      levels.push(peak)
      setLiveLevels(levels.slice(-BARS))
    }, SAMPLE_MS)
    stopMeter.current = () => {
      clearInterval(timer)
      void context.close()
      stopMeter.current = null
    }
    return levels
  }

  async function toggleRecording(item: Item) {
    const wasRecording = activity?.item === item && activity.kind === 'recording'
    stopActivity()
    if (wasRecording) return
    setError(null)

    // Browsers hide the microphone API entirely on plain http, except on localhost.
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(
        window.isSecureContext
          ? 'This browser cannot record audio.'
          : 'Recording needs a secure connection. Open this app over https, or at http://localhost on the machine running it.',
      )
      return
    }

    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (e) {
      const reason = (e as DOMException).name
      setError(
        reason === 'NotFoundError'
          ? 'No microphone was found. Connect one, then try again.'
          : reason === 'NotAllowedError'
            ? 'Microphone access was denied. Allow it for this site in your browser settings, then try again.'
            : `The microphone could not be started (${reason}).`,
      )
      return
    }

    const chunks: Blob[] = []
    let started = 0
    const levels = startMeter(stream)
    const mediaRecorder = new MediaRecorder(stream, { mimeType: pickMimeType() })
    mediaRecorder.onstart = () => {
      started = Date.now()
    }
    mediaRecorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data)
    }
    mediaRecorder.onstop = () => {
      stopMeter.current?.()
      stream.getTracks().forEach((track) => track.stop())
      const blob = new Blob(chunks, { type: mediaRecorder.mimeType })
      if (blob.size === 0) return
      const take: Take = {
        blob,
        url: URL.createObjectURL(blob),
        seconds: Math.max(1, Math.round((Date.now() - started) / 1000)),
        levels: summariseLevels(levels),
      }
      setTakes((previous) => {
        if (previous[item]) URL.revokeObjectURL(previous[item].url)
        return { ...previous, [item]: take }
      })
      setFlagged(({ [item]: _replaced, ...rest }) => rest)
    }
    recorder.current = mediaRecorder
    mediaRecorder.start()
    setElapsed(0)
    setLiveLevels([])
    setActivity({ item, kind: 'recording' })
  }

  function toggleReplay(item: Item) {
    const wasPlaying = activity?.item === item && activity.kind === 'playing'
    stopActivity()
    const take = takes[item]
    if (wasPlaying || !take) return
    const audio = new Audio(take.url)
    audio.onended = () => setActivity((a) => (a?.item === item && a.kind === 'playing' ? null : a))
    player.current = audio
    setActivity({ item, kind: 'playing' })
    void audio.play()
  }

  /** Upload every new take, then score; stop first if a transcript looks incomplete. */
  async function submit(anyway = false) {
    stopActivity()
    setError(null)
    try {
      for (const [index, item] of ITEMS.entries()) {
        const take = takes[item]!
        if (uploaded.current[item]?.blob === take.blob) continue
        setProgress(`Transcribing ${index + 1} of ${ITEMS.length}…`)
        const answer = await api.uploadAnswer(session.id, item, take.blob, take.seconds)
        uploaded.current[item] = { blob: take.blob, answer }
      }
      const suspect = Object.fromEntries(
        ITEMS.flatMap((item) => {
          const answer = uploaded.current[item]!.answer
          return answer.possibly_incomplete ? [[item, answer.transcript]] : []
        }),
      )
      setFlagged(suspect)
      if (!anyway && Object.keys(suspect).length > 0) {
        setProgress(null)
        return
      }
      setProgress('Scoring your answers…')
      onEvaluated(await api.evaluate(session.id))
    } catch (e) {
      setError((e as Error).message)
      setProgress(null)
    }
  }

  const submitting = progress !== null
  const recorded = ITEMS.filter((item) => takes[item]).length
  const allRecorded = recorded === ITEMS.length
  const anyFlagged = Object.keys(flagged).length > 0
  const isActive = (item: Item, kind: Activity['kind']) => activity?.item === item && activity.kind === kind

  return (
    <section className="sheet">
      <Stages current="Speak" />
      <div className="sheet-body">
        <h1>Answer from memory</h1>
        <p className="lede">
          The questions are spoken, not shown. Record again until you are happy with each answer.
        </p>
        {/* Unclear audio makes speech-to-text guess, and it guesses grammatical forms. */}
        <p className="recording-tip">
          For an accurate transcript, use earphones or a headset with a mic, in a quiet room, and
          keep speaking at a steady pace. When the audio is unclear, the transcript can quietly fix
          your mistakes, and then the advice cannot point them out.
        </p>
        {session.article.names.length > 0 && (
          <p className="names-hint">
            Names in the article: <strong>{session.article.names.join(', ')}</strong>
          </p>
        )}
        <div className="speed" role="group" aria-label="Question reading speed">
          <span>Question speed</span>
          {SPEEDS.map((speed) => (
            <button
              key={speed.label}
              aria-pressed={speed.rate === rate}
              disabled={submitting}
              onClick={() => chooseRate(speed.rate)}
            >
              {speed.label}
            </button>
          ))}
        </div>

        <ol className="tracks">
          {ITEMS.map((item) => {
            const take = takes[item]
            const recording = isActive(item, 'recording')
            return (
              <li key={item} className={recording ? 'track track-recording' : 'track'}>
                <div className="track-name">
                  <h2>{item === 'summary' ? 'Summary' : `Question ${item}`}</h2>
                  {item === 'summary' && <p>Retell the article in your own words.</p>}
                </div>
                <div className="track-signal">
                  {recording ? (
                    <Waveform levels={liveLevels} live />
                  ) : take ? (
                    <Waveform levels={take.levels} live={false} />
                  ) : (
                    <div className="wave wave-empty" aria-hidden="true" />
                  )}
                  <span className="track-status" role="status">
                    {recording
                      ? `Recording ${formatSeconds(elapsed)}`
                      : take
                        ? `Recorded ${formatSeconds(take.seconds)}`
                        : 'No recording yet'}
                  </span>
                </div>
                <div className="track-controls">
                  {item !== 'summary' && (
                    <button onClick={() => hearQuestion(item)} disabled={submitting}>
                      {isActive(item, 'speaking') ? 'Stop question' : 'Hear question'}
                    </button>
                  )}
                  <button
                    className={recording ? 'record record-on' : 'record'}
                    onClick={() => toggleRecording(item)}
                    disabled={submitting}
                  >
                    {recording ? 'Stop recording' : take ? 'Record again' : 'Record'}
                  </button>
                  <button onClick={() => toggleReplay(item)} disabled={submitting || !take || recording}>
                    {isActive(item, 'playing') ? 'Stop replay' : 'Replay'}
                  </button>
                </div>
                {flagged[item] !== undefined && (
                  <div className="track-warning" role="alert">
                    <p>
                      The transcript is much shorter than your recording, so some of your words may
                      have been missed. We heard:
                    </p>
                    <blockquote>{flagged[item]}</blockquote>
                    <p>Record again, or submit anyway if that is what you said.</p>
                  </div>
                )}
              </li>
            )
          })}
        </ol>
        {error && <p className="error">{error}</p>}
      </div>

      <div className="sheet-foot">
        <button
          className="primary"
          onClick={() => submit(anyFlagged)}
          disabled={!allRecorded || submitting || activity?.kind === 'recording'}
        >
          {progress ?? (anyFlagged ? 'Submit anyway' : 'Submit answers')}
        </button>
        <button
          disabled={submitting}
          onClick={() => {
            stopActivity()
            onBack()
          }}
        >
          Back to article
        </button>
        {!allRecorded && (
          <p className="muted">
            {recorded} of {ITEMS.length} recorded. Record all four to submit.
          </p>
        )}
      </div>
    </section>
  )
}
