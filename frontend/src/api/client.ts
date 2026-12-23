import type { components } from './schema'

type Schemas = components['schemas']
export type Meta = Schemas['Meta']
export type Level = Schemas['Level']
export type Session = Schemas['SessionOut']
export type SessionDetail = Schemas['SessionDetail']
export type SessionListItem = Schemas['SessionListItem']
export type Evaluation = Schemas['EvaluationOut']
export type ItemEvaluation = Schemas['ItemEvaluation']
export type Answer = Schemas['AnswerOut']
export type Item = Answer['item']

export const ITEMS: Item[] = ['summary', '1', '2', '3']

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? body.detail : response.statusText
    throw new Error(detail)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const api = {
  meta: () => request<Meta>('/meta'),
  createSession: (body: Schemas['SessionCreate']) =>
    request<Session>('/sessions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  listSessions: () => request<SessionListItem[]>('/sessions'),
  getSession: (id: number) => request<SessionDetail>(`/sessions/${id}`),
  uploadAnswer: (id: number, item: Item, audio: Blob, seconds: number) => {
    const form = new FormData()
    form.append('audio', audio, `${item}`)
    // The recording's length, which the backend needs to estimate the transcription cost.
    form.append('seconds', String(seconds))
    return request<Answer>(`/sessions/${id}/answers/${item}`, { method: 'POST', body: form })
  },
  answerAudioUrl: (id: number, item: Item) => `/api/sessions/${id}/answers/${item}/audio`,
  deleteSession: (id: number) => request<void>(`/sessions/${id}`, { method: 'DELETE' }),
  deleteAllSessions: () => request<void>('/sessions', { method: 'DELETE' }),
  evaluate: (id: number) => request<Evaluation>(`/sessions/${id}/evaluate`, { method: 'POST' }),
}
