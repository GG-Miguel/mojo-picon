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

  if (!list) return <section className="p-4 text-stone-400">Cargando la lista…</section>
  const shared = list.members.length > 1
  const anyChecked = Object.values(list.sections).some((lines) => lines.some((l) => l.checked))

  return (
    <section className="mx-auto w-full max-w-xl space-y-4 p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold text-stone-700">Lista de la compra</h2>
        <p className="text-sm text-stone-500">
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
          className="min-w-0 basis-full rounded-lg border border-stone-300 px-3 py-2 sm:basis-0 sm:flex-1"
        />
        <input
          value={quantity}
          onChange={(e) => setQuantity(e.target.value.replace(/[^\d.,]/g, ''))}
          inputMode="decimal"
          placeholder="Cant."
          aria-label="Cantidad (opcional)"
          className="w-20 rounded-lg border border-stone-300 px-2 py-2"
        />
        <select
          value={unit}
          onChange={(e) => setUnit(e.target.value)}
          aria-label="Unidad"
          disabled={!quantity}
          className="rounded-lg border border-stone-300 px-2 py-2 disabled:text-stone-300"
        >
          {UNITS.map((u) => (
            <option key={u}>{u}</option>
          ))}
        </select>
        <button
          disabled={busy || !text.trim()}
          className="flex-1 rounded-lg bg-picon px-4 py-2 font-medium text-white disabled:opacity-50 sm:flex-none"
        >
          Añadir
        </button>
      </form>
      {error && <p className="text-sm text-picon">{error}</p>}

      {orderedSections(list).map(([key, label, lines]) => (
        <div key={key}>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-stone-400">{label}</h3>
          <ul className="divide-y divide-stone-100 rounded-xl bg-white shadow-sm">
            {lines.map((line) => (
              <li key={line.id} className="flex items-center gap-3 px-3 py-2">
                <input
                  type="checkbox"
                  checked={line.checked}
                  disabled={busy}
                  onChange={() => act((t) => checkShoppingItem(t, line.id, !line.checked))}
                  aria-label={line.checked ? `Desmarcar ${line.name}` : `Marcar ${line.name} como comprado`}
                  className="h-5 w-5 accent-cilantro"
                />
                <div className="min-w-0 flex-1">
                  <p className={line.checked ? 'text-stone-400 line-through' : 'text-stone-800'}>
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
                  className="px-2 text-stone-300 hover:text-picon"
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {Object.keys(list.sections).length === 0 && (
        <p className="rounded-xl bg-white p-4 text-sm text-stone-500 shadow-sm">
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
