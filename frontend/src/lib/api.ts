import type {
  ChatEvent,
  Day,
  HouseholdState,
  Invite,
  JoinPreview,
  Profile,
  RecipeCard,
  ShoppingLine,
  ShoppingList,
} from './types'

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** The Spanish message of an API error ({"detail": "..."}), or a generic one. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    try {
      const detail = (JSON.parse(error.message) as { detail?: unknown }).detail
      if (typeof detail === 'string') return detail
    } catch {
      // not JSON
    }
    if (error.status === 429) return 'Demasiados intentos; prueba dentro de un minuto.'
  }
  return 'Algo ha fallado. Inténtalo de nuevo.'
}

const json = (body: unknown): RequestInit => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

async function request<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { ...(init.headers ?? {}), Authorization: `Bearer ${token}` },
  })
  if (!response.ok) throw new ApiError(response.status, await response.text())
  return (await response.json()) as T
}

export type ConsentState = {
  accepted: boolean
  version: string | null
  required_version: string
  contact: string
}

export const getConsent = (token: string) => request<ConsentState>(token, '/me/consent')
export const acceptConsent = (token: string, version: string) =>
  request<ConsentState>(token, '/me/consent', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ version }),
  })
export const deleteAccount = (token: string) =>
  request<{ deleted: boolean; traces_deleted: number | null }>(token, '/me', { method: 'DELETE' })

export const getDay = (token: string) => request<Day>(token, '/day')
export const getProfile = (token: string) => request<Profile>(token, '/me/profile')
export const putProfile = (token: string, profile: Profile) =>
  request<Profile>(token, '/me/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profile),
  })

// Household and shopping list (specs/shared-household.md). The household always comes from the token.

export const getHousehold = (token: string) => request<HouseholdState>(token, '/household')
export const setupHousehold = (token: string, name: string, displayName: string) =>
  request<HouseholdState>(token, '/household', {
    method: 'POST',
    ...json({ name, display_name: displayName }),
  })
export const createInvite = (token: string) =>
  request<Invite>(token, '/household/invites', { method: 'POST' })
export const previewJoin = (token: string, code: string) =>
  request<JoinPreview>(token, '/household/join', { method: 'POST', ...json({ code }) })
export const confirmJoin = (token: string, code: string, displayName: string) =>
  request<HouseholdState>(token, '/household/join', {
    method: 'POST',
    ...json({ code, display_name: displayName, confirm: true }),
  })
export const leaveHousehold = (token: string) =>
  request<HouseholdState>(token, '/household/leave', { method: 'POST' })
export const removeMember = (token: string, uid: string) =>
  request<HouseholdState>(token, `/household/members/${encodeURIComponent(uid)}`, { method: 'DELETE' })

export const getShopping = (token: string) => request<ShoppingList>(token, '/household/shopping')
export const addShoppingItem = (token: string, text: string, quantity?: number, unit?: string) =>
  request<ShoppingLine[]>(token, '/household/shopping/items', {
    method: 'POST',
    ...json({ items: [quantity ? { text, quantity, unit } : { text }] }),
  })
export const checkShoppingItem = (token: string, id: string, checked: boolean) =>
  request<ShoppingLine>(token, `/household/shopping/items/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    ...json({ checked }),
  })
export const removeShoppingItem = (token: string, id: string) =>
  request<{ removed: string }>(token, `/household/shopping/items/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
export const clearChecked = (token: string) =>
  request<{ removed: number }>(token, '/household/shopping/clear-checked', { method: 'POST' })

/**
 * POST /chat and read the Server-Sent Events as they arrive. EventSource is not used: it does not
 * support POST or the Authorization header (API y frontend: Contrato de eventos).
 */
export async function streamChat(
  token: string,
  message: string,
  sessionId: string | null,
  onEvent: (event: ChatEvent) => void,
  photo: File | null = null,
): Promise<void> {
  const form = new FormData()
  form.append('message', message)
  if (sessionId) form.append('session_id', sessionId)
  if (photo) form.append('photo', photo)
  const response = await fetch('/chat', {
    method: 'POST',
    body: form,
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!response.ok || !response.body) throw new ApiError(response.status, await response.text())

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    let end: number
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      const data = block
        .split('\n')
        .filter((line) => line.startsWith('data: '))
        .map((line) => line.slice(6))
        .join('\n')
      if (data) onEvent(JSON.parse(data) as ChatEvent)
    }
  }
}

export const getRecipes = (token: string) =>
  request<{ recipes: RecipeCard[] }>(token, '/recipes').then((r) => r.recipes)
export const deleteHouseholdRecipe = (token: string, id: string) =>
  request<{ removed: string }>(token, `/household/recipes/${encodeURIComponent(id)}`, { method: 'DELETE' })
