import { useEffect, useMemo, useRef, useState } from 'react'
import { streamChat } from '../lib/api'
import type { SourceRef, StepEvent } from '../lib/types'
import { AiNotice } from './AiNotice'
import { CameraIcon, CheckIcon, ChevronIcon, CloseIcon, SendIcon } from './Icons'
import { RichText } from './RichText'

const MAX_PHOTO_BYTES = 10 * 1024 * 1024 // same limit as the API
const SUGGESTIONS = [
  'He desayunado dos tostadas con aceite',
  'Esta tarde corro 10 km, ¿qué ceno?',
  '¿Cuánta proteína me queda hoy?',
  'Añade leche y plátanos a la lista',
]

type Turn = {
  user: string
  photo?: string // object URL of the photo, only for this page (never stored)
  steps: StepEvent[]
  answer?: string
  sources?: SourceRef[]
  trace?: string
  error?: string
}

export function Chat({
  token,
  onDayUpdated,
  dayBar,
}: {
  token: () => Promise<string>
  onDayUpdated: () => void
  dayBar?: React.ReactNode
}) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [photo, setPhoto] = useState<File | null>(null)
  const [photoError, setPhotoError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  const preview = useMemo(() => (photo ? URL.createObjectURL(photo) : ''), [photo])
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview)
    },
    [preview],
  )
  const sessionId = useRef<string | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  const update = (fn: (turn: Turn) => Turn) =>
    setTurns((all) => [...all.slice(0, -1), fn(all[all.length - 1])])

  async function send(event?: React.FormEvent, text?: string) {
    event?.preventDefault()
    const message = (text ?? input).trim() || (photo ? 'Esto es lo que he comido.' : '')
    if (!message || busy) return
    const sent = photo
    setInput('')
    setPhoto(null)
    setBusy(true)
    setTurns((all) => [
      ...all,
      { user: message, steps: [], photo: sent ? URL.createObjectURL(sent) : undefined },
    ])
    try {
      await streamChat(
        await token(),
        message,
        sessionId.current,
        (e) => {
          if (e.type === 'step') {
            update((t) => {
              const known = t.steps.some((s) => s.id === e.id)
              return { ...t, steps: known ? t.steps.map((s) => (s.id === e.id ? e : s)) : [...t.steps, e] }
            })
          } else if (e.type === 'final') {
            sessionId.current = e.session_id
            update((t) => ({ ...t, answer: e.text, sources: e.sources }))
          } else if (e.type === 'trace') {
            update((t) => ({ ...t, trace: e.url }))
          } else if (e.type === 'day_updated') {
            onDayUpdated()
          } else if (e.type === 'error') {
            update((t) => ({ ...t, error: e.message }))
          }
          bottom.current?.scrollIntoView({ behavior: 'smooth' })
        },
        sent,
      )
    } catch {
      update((t) => ({ ...t, error: 'No he podido conectar con Mojo. Inténtalo de nuevo.' }))
    } finally {
      setBusy(false)
    }
  }

  function pickPhoto(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null
    event.target.value = ''
    if (file && file.size > MAX_PHOTO_BYTES) {
      setPhotoError('La foto es demasiado grande (máximo 10 MB).')
      return
    }
    setPhotoError('')
    setPhoto(file)
  }

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-5">
          {turns.length === 0 && (
            <div className="mt-[8vh] animate-rise">
              <h2 className="text-4xl font-bold leading-tight text-stone-800 sm:text-5xl">
                ¿Qué has comido hoy?
              </h2>
              <p className="mt-3 text-stone-500">
                Cuéntamelo con tus palabras o con una foto del plato. También puedo ayudarte con el entreno y
                la lista de la compra.
              </p>
              <div className="mt-6 flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    onClick={() => send(undefined, s)}
                    disabled={busy}
                    className="rounded-full border border-stone-200 bg-surface px-4 py-2 text-sm text-stone-700 hover:border-picon/40 hover:text-picon"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {turns.map((turn, i) => (
            <div key={i} className="flex flex-col gap-2">
              <div className="ml-auto max-w-[85%] animate-rise rounded-3xl rounded-br-md bg-picon px-4 py-2.5 text-white">
                {turn.photo && (
                  <img src={turn.photo} alt="Foto enviada" className="mb-2 max-h-48 rounded-2xl" />
                )}
                {turn.user}
              </div>
              {turn.steps.length > 0 && <Steps steps={turn.steps} done={turn.answer !== undefined} />}
              {turn.answer !== undefined && (
                <div className="max-w-[92%] animate-rise rounded-3xl rounded-bl-md border border-stone-200/70 bg-surface px-4 py-3 leading-relaxed">
                  <RichText text={turn.answer} />
                  {turn.sources && turn.sources.length > 0 && <Sources sources={turn.sources} />}
                  {turn.trace && (
                    <a
                      className="mt-2 block text-xs text-stone-400 underline"
                      href={turn.trace}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Ver traza en Langfuse
                    </a>
                  )}
                </div>
              )}
              {turn.error && (
                <p className="animate-fade rounded-2xl bg-picon/10 px-4 py-2 text-sm text-picon-dark">
                  {turn.error}
                </p>
              )}
            </div>
          ))}
          {busy && turns[turns.length - 1]?.steps.length === 0 && <Thinking />}
          <div ref={bottom} />
        </div>
      </div>
      {dayBar}
      <div className="px-3 pb-2 pt-2">
        <div className="mx-auto max-w-3xl">
          {(photo || photoError) && (
            <div className="mb-2 flex animate-rise items-center gap-3 rounded-2xl border border-stone-200 bg-surface p-2 text-sm">
              {photo && (
                <>
                  <img src={preview} alt="Foto seleccionada" className="h-12 w-12 rounded-xl object-cover" />
                  <span className="min-w-0 flex-1 truncate text-stone-500">{photo.name}</span>
                  <button
                    type="button"
                    onClick={() => setPhoto(null)}
                    className="shrink-0 rounded-full p-1.5 text-stone-400 hover:bg-stone-100"
                    aria-label="Quitar foto"
                  >
                    <CloseIcon className="h-4 w-4" />
                  </button>
                </>
              )}
              {photoError && <span className="px-2 text-picon">{photoError}</span>}
            </div>
          )}
          <form
            onSubmit={send}
            className="flex items-end gap-1 rounded-[1.75rem] border border-stone-200 bg-surface p-1.5 shadow-sm transition-shadow focus-within:border-picon/50 focus-within:shadow-md"
          >
            <input
              ref={fileInput}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={pickPhoto}
              className="hidden"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => fileInput.current?.click()}
              title="Analizar una foto del plato"
              className="shrink-0 rounded-full p-2.5 text-stone-500 hover:bg-stone-100 hover:text-stone-800 disabled:opacity-40"
              aria-label="Subir foto"
            >
              <CameraIcon />
            </button>
            <textarea
              value={input}
              rows={1}
              onChange={(e) => {
                setInput(e.target.value)
                e.target.style.height = 'auto'
                e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  e.currentTarget.style.height = 'auto'
                  send()
                }
              }}
              maxLength={2000}
              placeholder="Escribe a Mojo…"
              aria-label="Mensaje"
              className="max-h-40 min-w-0 flex-1 resize-none border-0 bg-transparent px-1 py-2.5 leading-snug shadow-none focus:shadow-none"
            />
            <button
              disabled={busy || (!input.trim() && !photo)}
              aria-label="Enviar"
              className="shrink-0 rounded-full bg-picon p-2.5 text-white hover:bg-picon-dark disabled:bg-stone-200 disabled:text-stone-400"
            >
              <SendIcon />
            </button>
          </form>
          <div className="[&>p]:mt-1.5">
            <AiNotice />
          </div>
        </div>
      </div>
    </section>
  )
}

/** Before the first step arrives: three dots, so the wait does not look frozen. */
function Thinking() {
  return (
    <p role="status" className="flex animate-fade items-center gap-2 text-sm text-stone-400">
      <span className="flex gap-1" aria-hidden="true">
        {[0, 150, 300].map((d) => (
          <span
            key={d}
            className="h-1.5 w-1.5 animate-bounce rounded-full bg-stone-400"
            style={{ animationDelay: `${d}ms` }}
          />
        ))}
      </span>
      Mojo está pensando…
    </p>
  )
}

function Sources({ sources }: { sources: SourceRef[] }) {
  return (
    <div className="mt-3 border-t border-stone-100 pt-2 text-xs text-stone-500">
      <p className="font-medium text-stone-600">Fuentes</p>
      <ul className="mt-1 space-y-1">
        {sources.map((s) => (
          <li key={s.url + s.title}>
            {/^https:\/\//.test(s.url) ? (
              <a className="underline" href={s.url} target="_blank" rel="noreferrer">
                {s.title}
              </a>
            ) : (
              s.title
            )}
            <span className="text-stone-400"> · {s.tags.join(' · ')}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** One line per kind of step (four food searches are one «Consultando alimentos»): a spinner while
 * any of them runs, then ✓, or ✗ if one failed. Lines keep the order in which they started. */
function Steps({ steps, done }: { steps: StepEvent[]; done: boolean }) {
  const lines: { label: string; running: boolean; failed: boolean; detail?: string }[] = []
  for (const step of steps) {
    let line = lines.find((l) => l.label === step.label)
    if (!line) {
      line = { label: step.label, running: false, failed: false }
      lines.push(line)
    }
    line.running ||= step.status === 'start'
    line.failed ||= step.status === 'failed'
    if (step.detail) line.detail = step.detail
  }
  // Open while the agent works; once the answer is in, folded to one line (the user can open it)
  return (
    <details
      key={done ? 'done' : 'working'}
      className="group max-w-[92%] text-sm text-stone-500"
      open={!done}
    >
      <summary className="flex cursor-pointer list-none items-center gap-1.5 select-none [&::-webkit-details-marker]:hidden">
        <ChevronIcon className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
        {done
          ? `${lines.length} ${lines.length === 1 ? 'paso' : 'pasos'} del agente`
          : 'Mojo está trabajando'}
      </summary>
      <ul className="mt-1.5 space-y-1 border-l-2 border-stone-200 pl-3">
        {lines.map((l) => (
          <li key={l.label} className="flex animate-fade items-center gap-2">
            {l.running ? (
              <Spinner />
            ) : l.failed ? (
              <CloseIcon className="h-3.5 w-3.5 text-picon" />
            ) : (
              <CheckIcon className="h-3.5 w-3.5 text-cilantro" />
            )}
            <span>
              {l.label}
              {l.detail && <span className="text-stone-400"> · {l.detail}</span>}
            </span>
          </li>
        ))}
      </ul>
    </details>
  )
}

function Spinner() {
  return (
    <span
      role="status"
      aria-label="en curso"
      className="inline-block h-3.5 w-3.5 shrink-0 animate-spin rounded-full border-2 border-stone-200 border-t-picon"
    />
  )
}
