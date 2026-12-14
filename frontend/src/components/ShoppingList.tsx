import { useCallback, useEffect, useState } from 'react'
import {
  addShoppingItem,
  checkShoppingItem,
  clearChecked,
  errorMessage,
  getShopping,
  removeShoppingItem,
} from '../lib/api'
import type { ShoppingLine, ShoppingList as List } from '../lib/types'
import { CheckIcon, CloseIcon } from './Icons'

const POLL_MS = 10_000 // no real time: clients have no Firestore access (specs/shared-household.md)

// In the order of a walk through a Spanish supermarket; unknown sections go last, «otros» at the end
const SECTIONS: [string, string][] = [
  ['fruteria', 'Frutería'],
  ['panaderia', 'Panadería'],
  ['carniceria', 'Carnicería'],
  ['charcuteria', 'Charcutería'],
  ['pescaderia', 'Pescadería'],
  ['lacteos', 'Lácteos'],
  ['huevos', 'Huevos'],
  ['refrigerados', 'Refrigerados'],
  ['preparados', 'Preparados'],
  ['despensa', 'Despensa'],
  ['bebidas', 'Bebidas'],
  ['congelados', 'Congelados'],
  ['otros', 'Otros'],
]
const UNITS = ['unidad', 'paquete', 'g', 'kg', 'ml', 'l', 'docena', 'bote', 'lata', 'botella']

function orderedSections(list: List): [string, string, ShoppingLine[]][] {
  const known = new Map(SECTIONS)
  const keys = Object.keys(list.sections).sort((a, b) => {
    const rank = (k: string) => {
      const i = SECTIONS.findIndex(([key]) => key === k)
      return i < 0 ? SECTIONS.length - 1.5 : i
    }
    return rank(a) - rank(b)
  })
  return keys.map((k) => [k, known.get(k) ?? k, list.sections[k]])
}

export function ShoppingList({
  token,
  onOpenHousehold,
}: {
  token: () => Promise<string>
  onOpenHousehold: () => void
}) {
  const [list, setList] = useState<List | null>(null)
  const [text, setText] = useState('')
  const [quantity, setQuantity] = useState('')
  const [unit, setUnit] = useState('unidad')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setList(await getShopping(await token()))
    } catch (e) {
      setError(errorMessage(e))
    }
  }, [token])

  useEffect(() => {
    let alive = true
    const load = () =>
      token()
        .then(getShopping)
        .then((l) => alive && setList(l))
        .catch((e) => alive && setError(errorMessage(e)))
    load()
    const timer = setInterval(() => document.visibilityState === 'visible' && load(), POLL_MS)
    const onVisible = () => document.visibilityState === 'visible' && load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      alive = false
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [token])

  async function act(work: (t: string) => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await work(await token())
      await refresh()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  async function add(event: React.FormEvent) {
    event.preventDefault()
    const name = text.trim()
    if (!name) return
    const amount = quantity ? Number(quantity.replace(',', '.')) : undefined
    await act((t) => addShoppingItem(t, name, amount, amount ? unit : undefined))
    setText('')
    setQuantity('')
  }

  if (!list) return <section className="p-5 text-stone-400">Cargando la lista…</section>
  const shared = list.members.length > 1
  const anyChecked = Object.values(list.sections).some((lines) => lines.some((l) => l.checked))

  return (
    <section className="mx-auto w-full max-w-xl space-y-5 p-5">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-2xl font-bold text-stone-800">Lista de la compra</h2>
        <p className="shrink-0 rounded-full bg-surface px-3 py-1 text-sm text-stone-500">
          {list.pending === 0 ? 'No falta nada' : `Faltan ${list.pending}`}
        </p>
      </div>
      {shared ? (
        <p className="text-sm text-stone-500">
          Compartida con {list.members.join(' y ')} · {list.household}
        </p>
      ) : (
        <p className="text-sm text-stone-500">
          Solo la ves tú.{' '}
          <button onClick={onOpenHousehold} className="text-cilantro underline">
            Compártela con tu pareja
          </button>
        </p>
      )}

      <form onSubmit={add} className="flex flex-wrap gap-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Añadir: leche, papel de cocina…"
          maxLength={80}
          aria-label="Artículo"
          className="min-w-0 basis-full border border-stone-200 px-3 py-2.5 sm:basis-0 sm:flex-1"
        />
        <input
          value={quantity}
          onChange={(e) => setQuantity(e.target.value.replace(/[^\d.,]/g, ''))}
          inputMode="decimal"
          placeholder="Cant."
          aria-label="Cantidad (opcional)"
          className="w-20 border border-stone-200 px-3 py-2.5"
        />
        <select
          value={unit}
          onChange={(e) => setUnit(e.target.value)}
          aria-label="Unidad"
          disabled={!quantity}
          className="border border-stone-200 px-2 py-2.5 disabled:text-stone-300"
        >
          {UNITS.map((u) => (
            <option key={u}>{u}</option>
          ))}
        </select>
        <button
          disabled={busy || !text.trim()}
          className="flex-1 rounded-xl bg-picon px-5 py-2.5 font-medium text-white hover:bg-picon-dark disabled:bg-stone-200 disabled:text-stone-400 sm:flex-none"
        >
          Añadir
        </button>
      </form>
      {error && <p className="rounded-2xl bg-picon/10 px-4 py-2 text-sm text-picon-dark">{error}</p>}

      {orderedSections(list).map(([key, label, lines]) => (
        <div key={key}>
          <h3 className="mb-1.5 px-1 text-sm font-semibold text-stone-500">{label}</h3>
          <ul className="divide-y divide-stone-100 overflow-hidden rounded-2xl border border-stone-200/70 bg-surface">
            {lines.map((line) => (
              <li key={line.id} className="flex animate-fade items-center gap-3 px-3 py-2.5">
                <button
                  role="checkbox"
                  aria-checked={line.checked}
                  disabled={busy}
                  onClick={() => act((t) => checkShoppingItem(t, line.id, !line.checked))}
                  aria-label={line.checked ? `Desmarcar ${line.name}` : `Marcar ${line.name} como comprado`}
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 ${
                    line.checked
                      ? 'border-cilantro bg-cilantro text-surface'
                      : 'border-stone-300 text-transparent hover:border-cilantro'
                  }`}
                >
                  <CheckIcon className="h-3.5 w-3.5" />
                </button>
                <div className="min-w-0 flex-1">
                  <p
                    className={`transition-colors ${line.checked ? 'text-stone-400 line-through' : 'text-stone-800'}`}
                  >
                    {line.name}
                    {line.amount && <span className="ml-2 text-sm text-stone-500">{line.amount}</span>}
                  </p>
                  {shared && (
                    <p className="text-xs text-stone-400">
                      {line.checked && line.checked_by
                        ? `comprado por ${line.checked_by}`
                        : `añadido por ${line.added_by}`}
                    </p>
                  )}
                </div>
                <button
                  onClick={() => act((t) => removeShoppingItem(t, line.id))}
                  disabled={busy}
                  aria-label={`Quitar ${line.name}`}
                  className="rounded-full p-1.5 text-stone-300 hover:bg-picon/10 hover:text-picon"
                >
                  <CloseIcon className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {Object.keys(list.sections).length === 0 && (
        <p className="rounded-2xl border border-dashed border-stone-300 p-5 text-sm text-stone-500">
          La lista está vacía. Añade cosas aquí o pídeselas a Mojo en el chat («añade dos litros de leche»).
        </p>
      )}
      {anyChecked && (
        <button
          onClick={() => act(clearChecked)}
          disabled={busy}
          className="text-sm text-stone-500 underline"
        >
          Vaciar lo comprado
        </button>
      )}
    </section>
  )
}
