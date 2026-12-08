export interface Config { guestAccess: boolean; localSignIn: boolean; githubSignIn: boolean }
export interface Session { account: { name: string }; csrfToken: string }
export interface FranchiseChoice {
  code: string
  name: string
  purse: string
  size: number
  overseas: number
}
export type InviteLookup = { roomId: string } | { edition: string; teams: FranchiseChoice[] }
export interface Edition {
  id: string
  label: string
  teams?: FranchiseChoice[]
  poolSize?: number
  scored?: boolean
  variant?: "fresh" | null
  source?: "cricsheet-2026" | null
  classifiedRetained?: number
  asOf?: string
  overseasLimit?: number
  acceleratedAfter?: number
  synthetic: boolean
  mode: "solo" | "multiplayer"
  minRoster: number
  maxRoster: number
  rulesetId: string
  datasetId: string
}
export interface SoloRoom { teamCode?: string | null; roomId: string; edition: string; status: "LOBBY" | "ACTIVE" | "COMPLETE" }
export interface Lobby { roomId: string; edition: string; freeSeats: number }

export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...options })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(response.status, payload?.error?.message ?? "The service is temporarily unavailable.", payload?.error?.code)
  }
  if (payload === null) throw new ApiError(503, "The service is starting. Try again shortly.")
  return payload as T
}

export function mutation(csrf: string, body?: object): RequestInit {
  return {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf,
      "Idempotency-Key": crypto.randomUUID(),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
  }
}
