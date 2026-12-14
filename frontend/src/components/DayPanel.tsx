import type { Day } from '../lib/types'
import { MealIcon, RunIcon } from './Icons'

const fmt = (n: number) => Math.round(n).toLocaleString('es-ES')
const time = (iso: string) =>
  new Date(iso).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })

// Each macro keeps one colour across the app: protein red mojo, carbs gofio, fat olive oil
const MACROS = [
  ['Proteína', 'protein_g', 'bg-picon'],
  ['Hidratos', 'carbs_g', 'bg-gofio'],
  ['Grasas', 'fat_g', 'bg-aceite'],
] as const

export function DayPanel({ day }: { day: Day | null }) {
  if (!day) return <aside className="p-5 text-stone-400">Cargando el día…</aside>
  const { target, consumed, remaining } = day.balance
  const pct = Math.min(1, consumed.kcal / Math.max(target.target.kcal, 1))
  const entries = [...day.entries].sort((a, b) => a.timestamp.localeCompare(b.timestamp))
  return (
    <aside className="space-y-6 p-5">
      <h2 className="text-2xl font-bold text-stone-800">Hoy</h2>
      <div className="flex items-center gap-5">
        <svg
          viewBox="0 0 36 36"
          className="h-32 w-32 shrink-0 -rotate-90"
          role="img"
          aria-label={`${fmt(consumed.kcal)} de ${fmt(target.target.kcal)} kcal`}
        >
          <circle cx="18" cy="18" r="15.9" fill="none" stroke="var(--color-stone-100)" strokeWidth="3" />
          <circle
            cx="18"
            cy="18"
            r="15.9"
            fill="none"
            stroke="var(--color-cilantro)"
            strokeWidth="3"
            pathLength={100}
            strokeDasharray={`${pct * 100} 100`}
            strokeLinecap="round"
            className="transition-[stroke-dasharray] duration-700 ease-out"
          />
        </svg>
        <div>
          <p className="font-display text-5xl font-bold leading-none tracking-tight text-stone-800">
            {fmt(consumed.kcal)}
          </p>
          <p className="mt-1 text-sm text-stone-500">de {fmt(target.target.kcal)} kcal</p>
          <p className="mt-2 inline-block rounded-full bg-cilantro/10 px-2.5 py-0.5 text-sm font-medium text-cilantro">
            quedan {fmt(remaining.kcal)}
          </p>
          {target.training_kcal > 0 && (
            <p className="mt-1 text-xs text-stone-400">
              incluye +{fmt(target.training_kcal)} kcal de entreno
            </p>
          )}
        </div>
      </div>
      <div className="space-y-3">
        {MACROS.map(([name, key, color]) => {
          const got = consumed[key]
          const goal = target.target[key]
          return (
            <div key={key}>
              <div className="mb-1 flex justify-between text-sm">
                <span className="text-stone-600">{name}</span>
                <span className="tabular-nums text-stone-500">
                  <strong className="font-semibold text-stone-800">{fmt(got)}</strong> / {fmt(goal)} g
                </span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-stone-100">
                <div
                  className={`h-full rounded-full ${color} transition-[width] duration-700 ease-out`}
                  style={{ width: `${Math.min(100, (got / Math.max(goal, 1)) * 100)}%` }}
                />
              </div>
            </div>
          )
        })}
      </div>
      <div>
        <h3 className="mb-2 text-sm font-semibold text-stone-600">Registrado</h3>
        <ul className="space-y-2">
          {entries.map((e) => (
            <li key={e.id} className="flex gap-3 rounded-2xl bg-stone-50 p-3 text-sm">
              <span
                className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${
                  e.kind === 'meal' ? 'bg-picon/10 text-picon' : 'bg-cilantro/10 text-cilantro'
                }`}
              >
                {e.kind === 'meal' ? <MealIcon className="h-4 w-4" /> : <RunIcon className="h-4 w-4" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-stone-800">
                  {e.kind === 'meal'
                    ? e.items.map((i) => `${i.name ?? i.food_id} ${fmt(i.grams)} g`).join(', ')
                    : `${e.name ?? e.activity_id} · ${fmt(e.minutes)} min`}
                </p>
                <p className="text-xs text-stone-400">
                  {time(e.timestamp)} ·{' '}
                  {e.kind === 'meal' ? `${fmt(e.nutrients.kcal)} kcal` : `+${fmt(e.kcal)} kcal`}
                </p>
              </div>
            </li>
          ))}
          {entries.length === 0 && (
            <li className="rounded-2xl bg-stone-50 p-3 text-sm text-stone-500">
              Aún no has registrado nada hoy. Cuéntale a Mojo qué has comido.
            </li>
          )}
        </ul>
      </div>
    </aside>
  )
}
