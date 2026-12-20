import { useCallback, useEffect, useMemo, useState } from 'react'
import { allergenLabel } from '../lib/allergens'
import { deleteHouseholdRecipe, errorMessage, getRecipes } from '../lib/api'
import type { RecipeCard, RecipeKind } from '../lib/types'
import { ChevronIcon, SearchIcon } from './Icons'

type Filter = 'todas' | RecipeKind
const FILTERS: [Filter, string][] = [
  ['todas', 'Todas'],
  ['casa', 'De casa'],
  ['mia', 'Mías'],
  ['biblioteca', 'Biblioteca'],
]
// Household first: they are the ones the couple chose
const ORDER: Record<RecipeKind, number> = { casa: 0, mia: 1, biblioteca: 2 }

const plain = (text: string) => text.toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '')

/** «Recetas»: the library, the user's own recipes and the household's. Every figure comes from the API,
 * which computes it from the food table; recipes are saved by chatting with Mojo. */
export function Recipes({ token, onAskMojo }: { token: () => Promise<string>; onAskMojo: () => void }) {
  const [recipes, setRecipes] = useState<RecipeCard[] | null>(null)
  const [filter, setFilter] = useState<Filter>('todas')
  const [query, setQuery] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      setRecipes(await getRecipes(await token()))
    } catch (e) {
      setError(errorMessage(e))
    }
  }, [token])
  useEffect(() => {
    let alive = true
    token()
      .then(getRecipes)
      .then((r) => alive && setRecipes(r))
      .catch((e) => alive && setError(errorMessage(e)))
    return () => {
      alive = false
    }
  }, [token])

  const shown = useMemo(() => {
    const words = plain(query).split(/\s+/).filter(Boolean)
    return (recipes ?? [])
      .filter((r) => filter === 'todas' || r.kind === filter)
      .filter((r) => words.every((w) => plain([r.name, ...r.tags].join(' ')).includes(w)))
      .sort((a, b) => ORDER[a.kind] - ORDER[b.kind] || a.name.localeCompare(b.name, 'es'))
  }, [recipes, filter, query])

  async function remove(recipe: RecipeCard) {
    setError('')
    try {
      await deleteHouseholdRecipe(await token(), recipe.id)
      await load()
    } catch (e) {
      setError(errorMessage(e))
    }
  }

  if (!recipes && !error) return <section className="p-5 text-stone-400">Cargando recetas…</section>
  return (
    <section className="mx-auto w-full max-w-xl space-y-4 p-5">
      <div>
        <h2 className="text-2xl font-bold text-stone-800">Recetas</h2>
        <p className="mt-1 text-sm text-stone-500">
          Para añadir una, pega en el chat el enlace de un vídeo de YouTube o cuéntale a Mojo los
          ingredientes.{' '}
          <button onClick={onAskMojo} className="font-medium text-picon underline">
            Ir al chat
          </button>
        </p>
      </div>
      <label className="flex items-center gap-2 rounded-2xl border border-stone-200 bg-surface px-3 focus-within:border-picon/50">
        <SearchIcon className="h-4 w-4 shrink-0 text-stone-400" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Buscar: lentejas, cena, pescado…"
          aria-label="Buscar recetas"
          className="min-w-0 flex-1 border-0 bg-transparent py-2.5 shadow-none focus:shadow-none"
        />
      </label>
      <div className="-mx-1 flex gap-2 overflow-x-auto px-1" role="tablist" aria-label="Tipo de receta">
        {FILTERS.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={filter === key}
            onClick={() => setFilter(key)}
            className={`shrink-0 rounded-full border px-4 py-1.5 text-sm ${
              filter === key
                ? 'border-picon bg-picon text-white'
                : 'border-stone-200 bg-surface text-stone-600 hover:border-stone-300'
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      {error && <p className="rounded-2xl bg-picon/10 px-4 py-2 text-sm text-picon-dark">{error}</p>}
      <ul className="space-y-2">
        {shown.map((recipe) => (
          <Recipe key={recipe.id} recipe={recipe} onDelete={() => remove(recipe)} />
        ))}
      </ul>
      {shown.length === 0 && recipes && (
        <div className="rounded-2xl border border-dashed border-stone-300 p-5 text-sm text-stone-500">
          {filter === 'casa' || filter === 'mia' ? (
            <>
              <p>
                {filter === 'casa'
                  ? 'Aún no hay recetas de casa. Cuéntale una a Mojo y dile «guárdala para casa»: la veréis los dos.'
                  : 'Aún no has guardado recetas tuyas. Pega en el chat el enlace de un vídeo de YouTube o cuéntale a Mojo los ingredientes y las raciones.'}
              </p>
              <button onClick={onAskMojo} className="mt-3 font-medium text-picon underline">
                Ir al chat
              </button>
            </>
          ) : (
            <p>Ninguna receta coincide con la búsqueda.</p>
          )}
        </div>
      )}
      <p className="px-1 text-xs leading-relaxed text-stone-400">
        Las cifras de cada ración salen de la tabla de alimentos. Las recetas de la biblioteca aún no las ha
        revisado un dietista-nutricionista.
      </p>
    </section>
  )
}

function isYouTube(url: string) {
  try {
    const host = new URL(url).hostname
    return host === 'youtu.be' || host === 'youtube.com' || host.endsWith('.youtube.com')
  } catch {
    return false
  }
}

function Recipe({ recipe, onDelete }: { recipe: RecipeCard; onDelete: () => void }) {
  const [confirm, setConfirm] = useState(false)
  const s = recipe.serving
  return (
    <li>
      <details className="group overflow-hidden rounded-2xl border border-stone-200/70 bg-surface">
        <summary className="flex cursor-pointer list-none items-center gap-3 p-4 [&::-webkit-details-marker]:hidden">
          <div className="min-w-0 flex-1">
            <p className="font-medium text-stone-800">{recipe.name}</p>
            <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-stone-500">
              {s && (
                <span>
                  <strong className="font-semibold text-stone-700">{s.kcal}</strong> kcal ·{' '}
                  {Math.round(s.protein_g)} g proteína por ración
                </span>
              )}
              <Badge recipe={recipe} />
            </p>
            {recipe.my_allergens.length > 0 && (
              <p className="mt-1.5 text-xs font-medium text-picon-dark">
                Contiene {recipe.my_allergens.map(allergenLabel).join(', ').toLowerCase()} (en tu perfil)
              </p>
            )}
          </div>
          <ChevronIcon className="h-4 w-4 shrink-0 text-stone-400 transition-transform group-open:rotate-90" />
        </summary>
        <div className="animate-fade space-y-4 border-t border-stone-100 px-4 pb-4 pt-3 text-sm">
          {s && (
            <div className="grid grid-cols-4 gap-2 text-center">
              {(
                [
                  ['kcal', s.kcal, ''],
                  ['Proteína', s.protein_g, ' g'],
                  ['Hidratos', s.carbs_g, ' g'],
                  ['Grasas', s.fat_g, ' g'],
                ] as const
              ).map(([label, value, unit]) => (
                <div key={label} className="rounded-xl bg-stone-50 px-1 py-2">
                  <p className="font-display text-base font-semibold text-stone-800">
                    {Math.round(value)}
                    {unit}
                  </p>
                  <p className="text-[11px] text-stone-500">{label}</p>
                </div>
              ))}
            </div>
          )}
          {recipe.ingredients.length > 0 && (
            <div>
              <h4 className="mb-1 font-semibold text-stone-600">
                Ingredientes por ración{s ? ` (${Math.round(s.grams)} g)` : ''}
              </h4>
              <ul className="space-y-0.5 text-stone-700">
                {recipe.ingredients.map((i) => (
                  <li key={i.name} className="flex justify-between gap-3">
                    <span>{i.name}</span>
                    <span className="tabular-nums text-stone-500">{i.grams} g</span>
                  </li>
                ))}
              </ul>
              {recipe.servings && (
                <p className="mt-1 text-xs text-stone-400">La receta entera da {recipe.servings} raciones.</p>
              )}
            </div>
          )}
          {recipe.steps.length > 0 && (
            <div>
              <h4 className="mb-1 font-semibold text-stone-600">Pasos</h4>
              <ol className="list-decimal space-y-1 pl-5 text-stone-700">
                {recipe.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </div>
          )}
          {recipe.steps.length === 0 && recipe.kind !== 'biblioteca' && (
            <p className="text-xs text-stone-500">
              Sin pasos todavía: pídele a Mojo que te ayude a escribirlos y que vuelva a guardar la receta.
            </p>
          )}
          {recipe.source_url?.startsWith('https://') && (
            <a
              href={recipe.source_url}
              target="_blank"
              rel="noopener noreferrer nofollow"
              className="inline-block font-medium text-picon underline"
            >
              {isYouTube(recipe.source_url) ? 'Ver el vídeo original' : 'Ver la receta original'}
            </a>
          )}
          {recipe.allergens.length > 0 && (
            <p className="text-xs text-stone-500">
              Alérgenos: {recipe.allergens.map(allergenLabel).join(', ').toLowerCase()}
            </p>
          )}
          {recipe.can_delete &&
            (confirm ? (
              <div className="flex items-center gap-3">
                <span className="text-stone-600">¿Borrar para los dos?</span>
                <button
                  onClick={onDelete}
                  className="rounded-xl bg-red-700 px-3 py-1.5 font-medium text-white"
                >
                  Borrar
                </button>
                <button onClick={() => setConfirm(false)} className="text-stone-500 underline">
                  Cancelar
                </button>
              </div>
            ) : (
              <button onClick={() => setConfirm(true)} className="text-stone-500 underline hover:text-picon">
                Borrar de las recetas de casa
              </button>
            ))}
        </div>
      </details>
    </li>
  )
}

function Badge({ recipe }: { recipe: RecipeCard }) {
  if (recipe.kind === 'casa')
    return (
      <span className="rounded-full bg-cilantro/10 px-2 py-0.5 font-medium text-cilantro">
        De casa{recipe.added_by ? ` · ${recipe.added_by}` : ''}
      </span>
    )
  if (recipe.kind === 'mia')
    return <span className="rounded-full bg-picon/10 px-2 py-0.5 font-medium text-picon">Mía</span>
  return null
}
