import { useCallback, useEffect, useState } from 'react'
import {
  confirmJoin,
  createInvite,
  errorMessage,
  getHousehold,
  leaveHousehold,
  previewJoin,
  removeMember,
  setupHousehold,
} from '../lib/api'
import type { Household as H, Invite, JoinPreview } from '../lib/types'

const field = 'w-full rounded-xl border border-stone-200 px-3 py-2.5'
const primary =
  'rounded-xl bg-picon px-5 py-2.5 font-medium text-white hover:bg-picon-dark disabled:bg-stone-200 disabled:text-stone-400'
const card = 'space-y-3 rounded-3xl border border-stone-200/70 bg-surface p-5'

/**
 * Create the household, invite the partner with a code, join with one, see and manage the members
 * (specs/shared-household.md, UC-13). Only from here: the assistant cannot join or invite.
 */
export function Household({ token, defaultName }: { token: () => Promise<string>; defaultName: string }) {
  const [household, setHousehold] = useState<H | null | undefined>(undefined)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setHousehold((await getHousehold(await token())).household)
    } catch (e) {
      setError(errorMessage(e))
    }
  }, [token])

  useEffect(() => {
    token()
      .then(getHousehold)
      .then((r) => setHousehold(r.household))
      .catch((e) => setError(errorMessage(e)))
  }, [token])

  async function act<T>(work: (t: string) => Promise<T>): Promise<T | undefined> {
    setBusy(true)
    setError('')
    try {
      return await work(await token())
    } catch (e) {
      setError(errorMessage(e))
      return undefined
    } finally {
      setBusy(false)
    }
  }

  if (household === undefined) return <section className="p-5 text-stone-400">Cargando…</section>
  const me = household?.members.find((m) => m.me)
  const partner = household?.members.find((m) => !m.me)

  return (
    <section className="mx-auto w-full max-w-xl space-y-5 p-5">
      <h2 className="text-2xl font-bold text-stone-800">Hogar</h2>
      <p className="text-sm text-stone-500">
        Con tu pareja compartís la lista de la compra y las recetas de casa, cada uno desde su cuenta. Vuestro
        perfil, diario y conversaciones siguen siendo privados.
      </p>
      {error && <p className="rounded-2xl bg-picon/10 px-4 py-2 text-sm text-picon-dark">{error}</p>}

      {partner ? (
        <div className={card}>
          <p className="font-medium text-stone-800">{household!.name}</p>
          <ul className="space-y-1 text-sm text-stone-600">
            {household!.members.map((m) => (
              <li key={m.uid}>
                {m.display_name || 'Sin nombre'}
                {m.me && ' (tú)'}
                {m.role === 'owner' && <span className="text-stone-400"> · creó el hogar</span>}
              </li>
            ))}
          </ul>
          <Settings
            name={household!.name}
            displayName={me?.display_name ?? ''}
            busy={busy}
            onSave={async (name, displayName) => {
              const r = await act((t) => setupHousehold(t, name, displayName))
              if (r) setHousehold(r.household)
            }}
          />
          <div className="flex flex-wrap gap-3 pt-2 text-sm">
            {household!.my_role === 'owner' && (
              <button
                disabled={busy}
                className="text-stone-500 underline"
                onClick={async () => {
                  if (!confirm(`¿Quitar a ${partner.display_name} del hogar? Dejará de ver la lista.`)) return
                  const r = await act((t) => removeMember(t, partner.uid))
                  if (r) setHousehold(r.household)
                }}
              >
                Quitar a {partner.display_name}
              </button>
            )}
            <button
              disabled={busy}
              className="text-picon underline"
              onClick={async () => {
                if (!confirm('¿Salir del hogar? Dejarás de ver la lista compartida.')) return
                if (await act(leaveHousehold)) await refresh()
              }}
            >
              Salir del hogar
            </button>
          </div>
        </div>
      ) : (
        <>
          <CreateAndInvite
            household={household}
            defaultName={defaultName}
            busy={busy}
            act={act}
            onChanged={setHousehold}
          />
          <Join busy={busy} act={act} defaultName={me?.display_name || defaultName} onJoined={setHousehold} />
        </>
      )}
    </section>
  )
}

type Act = <T>(work: (t: string) => Promise<T>) => Promise<T | undefined>

function Settings({
  name,
  displayName,
  busy,
  onSave,
}: {
  name: string
  displayName: string
  busy: boolean
  onSave: (name: string, displayName: string) => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  const [n, setN] = useState(name)
  const [d, setD] = useState(displayName)
  if (!open)
    return (
      <button onClick={() => setOpen(true)} className="text-sm text-stone-500 underline">
        Cambiar nombres
      </button>
    )
  return (
    <form
      className="space-y-2"
      onSubmit={async (e) => {
        e.preventDefault()
        await onSave(n, d)
        setOpen(false)
      }}
    >
      <NameFields name={n} setName={setN} displayName={d} setDisplayName={setD} />
      <button disabled={busy || !d.trim()} className={primary}>
        Guardar
      </button>
    </form>
  )
}

function NameFields(props: {
  name: string
  setName: (v: string) => void
  displayName: string
  setDisplayName: (v: string) => void
}) {
  return (
    <>
      <label className="block text-sm text-stone-600">
        Nombre del hogar
        <input
          value={props.name}
          onChange={(e) => props.setName(e.target.value)}
          maxLength={60}
          placeholder="Casa"
          className={field}
        />
      </label>
      <label className="block text-sm text-stone-600">
        Tu nombre (lo verá tu pareja)
        <input
          value={props.displayName}
          onChange={(e) => props.setDisplayName(e.target.value)}
          maxLength={40}
          required
          className={field}
        />
      </label>
    </>
  )
}

function CreateAndInvite({
  household,
  defaultName,
  busy,
  act,
  onChanged,
}: {
  household: H | null
  defaultName: string
  busy: boolean
  act: Act
  onChanged: (h: H | null) => void
}) {
  const me = household?.members.find((m) => m.me)
  const [name, setName] = useState(household?.name ?? 'Casa')
  const [displayName, setDisplayName] = useState(me?.display_name || defaultName)
  const [invite, setInvite] = useState<Invite | null>(null)
  const ready = Boolean(household && me?.display_name)

  async function save(event: React.FormEvent) {
    event.preventDefault()
    const r = await act((t) => setupHousehold(t, name, displayName))
    if (r) onChanged(r.household)
  }

  async function share(code: string) {
    const text = `Únete a mi hogar en Mojo Picón con este código: ${code}`
    if (navigator.share) await navigator.share({ text }).catch(() => undefined)
    else await navigator.clipboard?.writeText(code)
  }

  return (
    <div className={card}>
      <h3 className="text-lg font-semibold text-stone-800">Invitar a tu pareja</h3>
      {!ready ? (
        <form onSubmit={save} className="space-y-2">
          <NameFields
            name={name}
            setName={setName}
            displayName={displayName}
            setDisplayName={setDisplayName}
          />
          <button disabled={busy || !displayName.trim()} className={primary}>
            Crear el hogar
          </button>
        </form>
      ) : invite ? (
        <div className="space-y-2 text-sm text-stone-600">
          <p>Pásale este código. Solo sirve una vez y caduca en 48 horas:</p>
          <p className="select-all rounded-2xl bg-stone-50 py-4 text-center font-mono text-3xl tracking-widest text-stone-800">
            {invite.code}
          </p>
          <p className="text-xs text-stone-400">
            Caduca el{' '}
            {new Date(invite.expires_at).toLocaleString('es-ES', { dateStyle: 'short', timeStyle: 'short' })}
          </p>
          <div className="flex gap-3">
            <button onClick={() => share(invite.code)} className={primary}>
              Compartir
            </button>
            <button
              onClick={async () => setInvite((await act(createInvite)) ?? invite)}
              disabled={busy}
              className="text-stone-500 underline"
            >
              Generar otro
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-2 text-sm text-stone-600">
          <p>
            Tu hogar «{household!.name}» está listo. Genera un código para que tu pareja se una desde su
            cuenta.
          </p>
          <button
            onClick={async () => setInvite((await act(createInvite)) ?? null)}
            disabled={busy}
            className={primary}
          >
            Generar código
          </button>
        </div>
      )}
    </div>
  )
}

function Join({
  busy,
  act,
  defaultName,
  onJoined,
}: {
  busy: boolean
  act: Act
  defaultName: string
  onJoined: (h: H | null) => void
}) {
  const [code, setCode] = useState('')
  const [preview, setPreview] = useState<JoinPreview | null>(null)
  const [displayName, setDisplayName] = useState(defaultName)

  return (
    <div className={card}>
      <h3 className="text-lg font-semibold text-stone-800">¿Te han invitado?</h3>
      {!preview ? (
        <form
          className="flex gap-2"
          onSubmit={async (e) => {
            e.preventDefault()
            setPreview((await act((t) => previewJoin(t, code))) ?? null)
          }}
        >
          <input
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="ABCD-2345"
            maxLength={24}
            autoCapitalize="characters"
            aria-label="Código de invitación"
            className={`${field} font-mono tracking-widest`}
          />
          <button disabled={busy || code.trim().length < 4} className={primary}>
            Ver
          </button>
        </form>
      ) : (
        <form
          className="space-y-2 text-sm text-stone-600"
          onSubmit={async (e) => {
            e.preventDefault()
            const r = await act((t) => confirmJoin(t, code, displayName))
            if (r) onJoined(r.household)
          }}
        >
          <p>
            Vas a unirte a «{preview.name}», con {preview.members.join(' y ')}. Lo que tengas pendiente en tu
            lista pasará a la compartida.
          </p>
          <label className="block">
            Tu nombre (lo verá tu pareja)
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              maxLength={40}
              required
              className={field}
            />
          </label>
          <div className="flex gap-3">
            <button disabled={busy || !displayName.trim()} className={primary}>
              Unirme
            </button>
            <button type="button" onClick={() => setPreview(null)} className="text-stone-500 underline">
              Cancelar
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
