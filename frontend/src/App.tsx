import { useCallback, useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { AiNotice } from './components/AiNotice'
import { Chat } from './components/Chat'
import { DayPanel } from './components/DayPanel'
import { EmailLogin } from './components/EmailLogin'
import { Household } from './components/Household'
import { BookIcon, ChatIcon, GoogleIcon, HomeIcon, ListIcon, TodayIcon } from './components/Icons'
import { ConsentScreen, PrivacyDialog } from './components/Privacy'
import { ProfileForm } from './components/ProfileForm'
import { Recipes } from './components/Recipes'
import { ShoppingList } from './components/ShoppingList'
import {
  acceptConsent,
  ApiError,
  deleteAccount,
  getConsent,
  getDay,
  getProfile,
  putProfile,
  type ConsentState,
} from './lib/api'
import {
  authConfigured,
  checkVerified,
  devMode,
  resendVerification,
  signIn,
  signOut,
  watchSession,
  type Session,
} from './lib/auth'
import type { Day, Profile } from './lib/types'

export default function App() {
  const [session, setSession] = useState<Session | null | undefined>(undefined)
  const [hasProfile, setHasProfile] = useState<boolean | undefined>(undefined)
  const [day, setDay] = useState<Day | null>(null)
  const [editing, setEditing] = useState<Profile | null>(null) // open profile editor (chat stays mounted)
  const [consent, setConsent] = useState<ConsentState | undefined>(undefined)
  const [privacyOpen, setPrivacyOpen] = useState(false)
  const [view, setView] = useState<View>('coach') // the chat stays mounted while another view is open

  useEffect(() => watchSession(setSession), [])

  const refreshDay = useCallback(async () => {
    if (session) setDay(await getDay(await session.token()))
  }, [session])

  useEffect(() => {
    if (!session?.verified) return
    session
      .token()
      .then(getConsent)
      .then(setConsent)
      .catch(() => setConsent(undefined))
  }, [session])

  useEffect(() => {
    if (!session?.verified || !consent?.accepted) return
    session
      .token()
      .then(getProfile)
      .then(() => {
        setHasProfile(true)
        return refreshDay()
      })
      .catch((e) => setHasProfile(e instanceof ApiError && e.status === 404 ? false : undefined))
  }, [session, consent, refreshDay])

  if (session === undefined) return <Centered>Cargando…</Centered>
  if (!authConfigured)
    return <Centered>Falta la configuración de Firebase (ver frontend/.env.example).</Centered>
  if (session === null) {
    return (
      <div className="flex min-h-full items-center justify-center p-6">
        <div className="w-full max-w-sm animate-rise">
          <Wordmark className="text-5xl" />
          <p className="mt-2 text-lg text-stone-500">
            Dale sabor a tu vida: comida, entreno y lista de la compra.
          </p>
          <button
            onClick={signIn}
            className="mt-8 flex w-full items-center justify-center gap-3 rounded-2xl border border-stone-200 bg-surface px-6 py-3 font-medium text-stone-800 shadow-sm hover:border-stone-300"
          >
            <GoogleIcon /> Entrar con Google
          </button>
          <div className="my-6 flex items-center gap-3 text-sm text-stone-400">
            <span className="h-px flex-1 bg-stone-200" />o con tu email
            <span className="h-px flex-1 bg-stone-200" />
          </div>
          <EmailLogin />
          <AiNotice />
        </div>
      </div>
    )
  }
  if (!session.verified) {
    return <VerifyEmail onVerified={(s) => setSession(s)} session={session} />
  }
  if (consent === undefined) return <Centered>Cargando…</Centered>
  if (!consent.accepted) {
    return (
      <ConsentScreen
        contact={consent.contact}
        onAccept={async () =>
          setConsent(await acceptConsent(await session.token(), consent.required_version))
        }
        onLeave={signOut}
      />
    )
  }

  const go = (next: View) => {
    if (next === view) return
    const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown }
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (doc.startViewTransition && !still) doc.startViewTransition(() => flushSync(() => setView(next)))
    else setView(next)
  }

  return (
    <div className="flex h-full flex-col text-stone-800">
      <header className="relative z-20 flex items-center justify-between gap-3 border-b border-stone-200/70 bg-surface/80 px-4 py-2.5 backdrop-blur">
        <Wordmark className="text-xl" />
        {hasProfile && (
          <nav className="max-md:hidden" aria-label="Secciones">
            <Tabs view={view} onChange={go} views={VIEWS.filter(([key]) => key !== 'today')} />
          </nav>
        )}
        <AccountMenu
          name={session.name}
          onProfile={hasProfile ? async () => setEditing(await getProfile(await session.token())) : undefined}
          onPrivacy={() => setPrivacyOpen(true)}
          onSignOut={devMode ? undefined : signOut}
        />
      </header>
      {hasProfile === false ? (
        <main className="min-h-0 flex-1 overflow-y-auto">
          <ProfileForm
            onSave={async (profile) => {
              await putProfile(await session.token(), profile)
              setHasProfile(true)
              await refreshDay()
            }}
          />
        </main>
      ) : (
        <>
          {view === 'recipes' && (
            <main className="min-h-0 flex-1 overflow-y-auto">
              <Recipes token={session.token} onAskMojo={() => go('coach')} />
            </main>
          )}
          {view === 'list' && (
            <main className="min-h-0 flex-1 overflow-y-auto">
              <ShoppingList token={session.token} onOpenHousehold={() => go('household')} />
            </main>
          )}
          {view === 'household' && (
            <main className="min-h-0 flex-1 overflow-y-auto">
              <Household token={session.token} defaultName={firstName(session.name)} />
            </main>
          )}
          {view === 'today' && (
            <main className="min-h-0 flex-1 overflow-y-auto md:hidden">
              <div className="mx-auto max-w-xl">
                <DayPanel day={day} />
              </div>
            </main>
          )}
          {/* The chat stays mounted on every tab, so a conversation is not lost; on wide screens
              «Hoy» sits beside it instead of on its own tab. */}
          <main
            className={`min-h-0 flex-1 md:flex-row ${
              view === 'coach' ? 'flex flex-col' : view === 'today' ? 'hidden md:flex' : 'hidden'
            }`}
          >
            <Chat
              token={session.token}
              onDayUpdated={refreshDay}
              dayBar={<DayBar day={day} onOpen={() => go('today')} />}
            />
            <div className="overflow-y-auto border-l border-stone-200/70 bg-surface max-md:hidden md:w-80">
              <DayPanel day={day} />
            </div>
          </main>
          {hasProfile && (
            <nav
              aria-label="Secciones"
              className="border-t border-stone-200/70 bg-surface/90 px-2 pb-[max(0.25rem,env(safe-area-inset-bottom))] pt-1 backdrop-blur md:hidden"
            >
              <Tabs view={view} onChange={go} views={VIEWS} bottom />
            </nav>
          )}
        </>
      )}
      {editing && (
        <div className="fixed inset-0 z-20 animate-fade overflow-y-auto bg-stone-900/40 p-4 backdrop-blur-sm">
          <div className="mx-auto max-w-md animate-sheet rounded-3xl bg-surface shadow-xl">
            <ProfileForm
              initial={editing}
              onCancel={() => setEditing(null)}
              onSave={async (profile) => {
                await putProfile(await session.token(), profile)
                setEditing(null)
                await refreshDay() // new targets for the day
              }}
            />
          </div>
        </div>
      )}
      {privacyOpen && (
        <PrivacyDialog
          contact={consent.contact}
          onClose={() => setPrivacyOpen(false)}
          onDelete={async () => {
            await deleteAccount(await session.token())
            setPrivacyOpen(false)
            setHasProfile(undefined)
            setConsent({ ...consent, accepted: false, version: null }) // nothing left: back to the terms
            await signOut()
          }}
        />
      )}
    </div>
  )
}

type View = 'coach' | 'today' | 'recipes' | 'list' | 'household'
const VIEWS: [View, string, (p: { className?: string }) => React.ReactNode][] = [
  ['coach', 'Mojo', ChatIcon],
  ['today', 'Hoy', TodayIcon], // own tab on phones only
  ['recipes', 'Recetas', BookIcon],
  ['list', 'Lista', ListIcon],
  ['household', 'Hogar', HomeIcon],
]

/** Section switcher: a segmented control in the header, or the tab bar at the bottom on phones. */
function Tabs({
  view,
  onChange,
  views,
  bottom = false,
}: {
  view: View
  onChange: (v: View) => void
  views: typeof VIEWS
  bottom?: boolean
}) {
  if (bottom) {
    return (
      <div className="grid grid-cols-5">
        {views.map(([key, label, Icon]) => {
          const on = view === key
          return (
            <button
              key={key}
              onClick={() => onChange(key)}
              aria-current={on ? 'page' : undefined}
              className={`flex flex-col items-center gap-0.5 py-1.5 text-[11px] font-medium ${on ? 'text-picon' : 'text-stone-500'}`}
            >
              <span className={`rounded-full px-3.5 py-1 transition-colors ${on ? 'bg-picon/10' : ''}`}>
                <Icon className="h-5 w-5" />
              </span>
              {label}
            </button>
          )
        })}
      </div>
    )
  }
  return (
    <div className="flex gap-1 rounded-full bg-stone-100 p-1 text-sm">
      {views.map(([key, label]) => (
        <button
          key={key}
          onClick={() => onChange(key)}
          aria-current={view === key ? 'page' : undefined}
          className={`rounded-full px-4 py-1.5 font-medium ${
            view === key ? 'bg-surface text-picon shadow-sm' : 'text-stone-500 hover:text-stone-800'
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  )
}

/** Name, profile, privacy and sign out, behind the account button. */
function AccountMenu({
  name,
  onProfile,
  onPrivacy,
  onSignOut,
}: {
  name: string
  onProfile?: () => void
  onPrivacy: () => void
  onSignOut?: () => void
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !box.current?.contains(e.target as Node))
        setOpen(false)
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])
  const item = 'block w-full rounded-xl px-3 py-2 text-left hover:bg-stone-100'
  const pick = (action?: () => void) => () => {
    setOpen(false)
    action?.()
  }
  return (
    <div ref={box} className="relative">
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label="Cuenta"
        className="flex h-9 w-9 items-center justify-center rounded-full bg-cilantro font-display font-semibold text-surface"
      >
        {(name.trim()[0] ?? '?').toUpperCase()}
      </button>
      {open && (
        <div
          role="menu"
          className="absolute right-0 top-11 z-30 w-56 origin-top-right animate-sheet rounded-2xl border border-stone-200 bg-surface p-1.5 text-sm shadow-lg"
        >
          <p className="truncate px-3 py-2 text-stone-500">{name}</p>
          {onProfile && (
            <button role="menuitem" className={item} onClick={pick(onProfile)}>
              Perfil y objetivos
            </button>
          )}
          <button role="menuitem" className={item} onClick={pick(onPrivacy)}>
            Privacidad y datos
          </button>
          {onSignOut && (
            <button role="menuitem" className={`${item} text-picon`} onClick={pick(onSignOut)}>
              Cerrar sesión
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** On phones, above the message box: today's kcal at a glance; it opens «Hoy». */
function DayBar({ day, onOpen }: { day: Day | null; onOpen: () => void }) {
  if (!day) return null
  const { target, consumed, remaining } = day.balance
  const pct = Math.min(100, (consumed.kcal / Math.max(target.target.kcal, 1)) * 100)
  const fmt = (n: number) => Math.round(n).toLocaleString('es-ES')
  return (
    <button
      onClick={onOpen}
      className="flex w-full items-center gap-3 px-4 pt-2 text-left text-xs text-stone-500 md:hidden"
    >
      <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-stone-200">
        <span
          className="block h-full rounded-full bg-cilantro transition-[width] duration-700 ease-out"
          style={{ width: `${pct}%` }}
        />
      </span>
      <span>
        <strong className="font-display text-sm text-stone-800">{fmt(consumed.kcal)}</strong> de{' '}
        {fmt(target.target.kcal)} kcal · quedan {fmt(remaining.kcal)}
      </span>
    </button>
  )
}

function Wordmark({ className = '' }: { className?: string }) {
  return (
    <h1 className={`font-display font-extrabold leading-none tracking-tight text-picon ${className}`}>
      Mojo <span className="font-light text-cilantro">Picón</span>
    </h1>
  )
}

/** A suggestion for the name the partner will see: the first word of the account's name, not an email. */
function firstName(name: string): string {
  return name.includes('@') ? '' : (name.split(' ')[0] ?? '')
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-1 p-6 text-center">{children}</div>
  )
}

/** An email account whose address is not confirmed yet: the API rejects it until it is. */
function VerifyEmail({ session, onVerified }: { session: Session; onVerified: (s: Session) => void }) {
  const [message, setMessage] = useState('')
  return (
    <Centered>
      <h1 className="text-3xl font-bold text-stone-800">Confirma tu email</h1>
      <p className="max-w-xs text-center text-stone-600">
        Te hemos enviado un enlace a {session.name}. Ábrelo y vuelve aquí.
      </p>
      <button
        onClick={async () =>
          (await checkVerified())
            ? onVerified({ ...session, verified: true })
            : setMessage('Todavía no consta como confirmado.')
        }
        className="mt-4 rounded-2xl bg-picon px-6 py-3 font-medium text-white hover:bg-picon-dark"
      >
        Ya lo he confirmado
      </button>
      <div className="mt-2 flex gap-3 text-sm text-stone-500">
        <button
          onClick={async () => {
            await resendVerification()
            setMessage('Enlace reenviado.')
          }}
          className="underline"
        >
          Reenviar el enlace
        </button>
        <button onClick={signOut} className="underline">
          Salir
        </button>
      </div>
      {message && <p className="text-sm text-stone-600">{message}</p>}
    </Centered>
  )
}
