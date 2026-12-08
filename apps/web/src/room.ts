import { useEffect, useRef } from "react"
import { create } from "zustand"

export interface Form {
  sample_match_count: number
  sample_first_match: string
  sample_last_match: string
  batting_runs: number
  batting_average: number | null
  batting_strike_rate: number | null
  wickets: number
  bowling_economy: number | null
  fours: number
  sixes: number
  credited_catches: number
  credited_stumpings: number
}

export interface Overall {
  matchCount: number
  firstMatch: string
  lastMatch: string
  battingInnings: number
  runs: number
  ballsFaced: number
  dismissals: number
  bowlingInnings: number
  ballsBowled: number
  runsConceded: number
  wickets: number
}

export interface PlayerInfo {
  roleGroup?: "BAT" | "BOWL" | "AR" | null
  keeper?: boolean
  playingRole?: string | null
  bowlingType?: "Pace" | "Spin" | null
  profileSource?: string | null
  overall?: Overall | null
  overseas?: boolean
  country?: string
  setCode?: string
  category?: string
  priorTeams?: string[]
  reserveSource?: string
  hand?: string | null
  bowling?: string | null
  iplMatches?: number | null
  form?: Form | null
}

export interface Candidate extends PlayerInfo {
  position: number
  name: string
  role: string
  reserveMinor: string
}

export interface Acquisition extends PlayerInfo {
  retained?: boolean
  feeMinor?: string
  feeExcessMinor?: string
  position: number
  name: string
  role: string
  priceMinor: string
}

export interface Seat {
  franchise?: string
  manager?: string | null
  seat: number
  name: string
  remainingMinor: string
  bot?: boolean
  squad?: Acquisition[]
}

interface Lot extends PlayerInfo {
  id: string
  athlete: string
  role: string
  position: number
  rating: number
  reserveMinor: string
  nextBidMinor: string
  leaderSeat: number | null
  leaderMinor: string | null
  deadlineAt: string
  closed: boolean
}

export interface TeamStrength {
  seat: number
  code: string
  franchise: string
  strength: number
  batting: number
  bowling: number
  depth: number
  eligible: boolean
  keeper: boolean
  squadSize: number
  covered: number
  squadCovered: number
  xi: { name: string; slot: "BAT" | "BOWL"; overseas: boolean; keeper: boolean }[]
}

export interface AuctionResults {
  method: string
  teams: TeamStrength[]
  winners: number[]
}

interface Round {
  results?: AuctionResults
  nominatedSeats?: number[]
  stage?: "opening" | "accelerated" | "recall"
  pendingRound?: "accelerated" | "recall" | null
  candidates?: Candidate[]
}

interface Room extends Round {
  unit?: string
  variant?: "fresh" | null
  source?: "cricsheet-2026" | null
  privateRoom?: boolean
  publicRoom?: boolean
  joinCode?: string | null
  asOf?: string
  overseasLimit?: number
  roomId: string
  status: "LOBBY" | "ACTIVE" | "COMPLETE"
  edition: string
  mode: "solo" | "multiplayer"
  lotCount: number
  minRoster: number
  maxRoster: number
  roleLimit: number
  minReserveMinor: string
  nextLotAt: string | null
  yourSeat: number
  isHost: boolean
  seats: Seat[]
  lot: Lot | null
}

interface Bid {
  type: "bid.place"
  commandId: string
  lotId: string
  amountMinor: string
}

type AuctionEvent =
  | { eventType: "member.joined"; data: Seat }
  | { eventType: "room.started" | "lot.opened"; data: Round & { lot: Lot; lotCount?: number } }
  | { eventType: "round.nominated"; data: { seat: number } }
  | { eventType: "round.changed"; data: Round & Pick<Room, "status" | "lotCount"> }
  | { eventType: "bid.accepted"; data: { deadlineAt?: string; leaderSeat: number; amountMinor: string; nextBidMinor: string } }
  | { eventType: "lot.closed"; data: Round & {
    winnerSeat?: number; remainingMinor?: string; roomComplete?: boolean;
    nextLotAt?: string | null; acquisition?: Acquisition
  } }

type RoomEvent = { type: "room.event"; seq: string } & AuctionEvent

type Frame =
  | { type: "room.snapshot"; asOfSeq: string; state: Room }
  | { type: "sync.complete"; asOfSeq: string; serverTime: string }
  | { type: "pong"; serverTime: string }
  | { type: "command.result"; commandId: string; status: "accepted" | "rejected"; code?: string; eventSeq?: string }
  | RoomEvent

interface RoomState {
  room: Room | null
  seq: string | null
  online: boolean
  pending: boolean
  waitingFor: string | null
  feedback: string
  clockOffset: number
}

const initial: RoomState = {
  room: null, seq: null, online: false, pending: false,
  waitingFor: null, feedback: "", clockOffset: 0,
}

export const useRoomState = create<RoomState>(() => initial)

function applyEvent(room: Room, event: RoomEvent): Room {
  switch (event.eventType) {
    case "member.joined":
      return { ...room, seats: room.seats.some(seat => seat.seat === event.data.seat)
        ? room.seats.map(seat => seat.seat === event.data.seat ? event.data : seat)
        : [...room.seats, event.data] }
    case "room.started":
    case "lot.opened":
      return { ...room, ...event.data, status: "ACTIVE", joinCode: null, nextLotAt: null }
    case "round.nominated":
      return { ...room, nominatedSeats: [...new Set([...(room.nominatedSeats ?? []), event.data.seat])] }
    case "round.changed":
      return { ...room, ...event.data, nextLotAt: null }
    case "bid.accepted":
      return room.lot ? { ...room, lot: {
        ...room.lot, leaderSeat: event.data.leaderSeat, leaderMinor: event.data.amountMinor,
        nextBidMinor: event.data.nextBidMinor, deadlineAt: event.data.deadlineAt ?? room.lot.deadlineAt,
      } } : room
    case "lot.closed":
      return {
        ...room, stage: event.data.stage, pendingRound: event.data.pendingRound, candidates: event.data.candidates,
        results: event.data.results ?? room.results, nominatedSeats: event.data.nominatedSeats,
        status: event.data.roomComplete === false ? "ACTIVE" : "COMPLETE",
        lot: room.lot ? { ...room.lot, closed: true } : null,
        nextLotAt: event.data.nextLotAt ?? null,
        seats: room.seats.map(seat => {
          const { acquisition, remainingMinor, winnerSeat } = event.data
          if (seat.seat !== winnerSeat || remainingMinor === undefined) return seat
          return { ...seat, remainingMinor, squad: acquisition
            ? [...(seat.squad ?? []), acquisition] : seat.squad }
        }),
      }
  }
}

const bidErrors: Record<string, string> = {
  OVERSEAS_LIMIT: "Your overseas places are full.",
  INVALID_INCREMENT: "The next allowed bid has changed.",
  BID_TOO_LOW: "Another bid changed the price.",
  ALREADY_LEADING: "Your bid already leads.",
  BID_CLOSED: "This lot has closed.",
  LOT_MISMATCH: "This lot is no longer active.",
  INSUFFICIENT_BUDGET: "Your available purse must also cover your required remaining spots.",
  ROSTER_LIMIT: "Your squad is full.",
  ROLE_LIMIT: "You’ve filled this role’s quota.",
  RATE_LIMITED: "Please wait a moment before bidding again.",
}

export function useAuctionRoom(roomId: string | null, active: boolean) {
  const socket = useRef<WebSocket | null>(null)
  const pending = useRef<Bid | null>(null)
  const key = roomId ? "auctionarena.pending." + roomId : null

  useEffect(() => {
    useRoomState.setState(initial)
    if (!key || !roomId || !active) return
    try {
      const cached = sessionStorage.getItem(key)
      pending.current = cached ? JSON.parse(cached) as Bid : null
    } catch {
      pending.current = null
    }
    useRoomState.setState({ pending: pending.current !== null })
    let closed = false
    let timer: number | undefined
    let heartbeat: number | undefined
    let attempt = 0

    function open() {
      const protocol = location.protocol === "https:" ? "wss:" : "ws:"
      const connection = new WebSocket(protocol + "//" + location.host + "/ws/v1/rooms/" + roomId, "auctionarena.v1")
      socket.current = connection
      connection.onopen = () => {
        connection.send(JSON.stringify({
          type: "room.resume", lastAppliedSeq: useRoomState.getState().seq,
        }))
        heartbeat = window.setInterval(() => {
          if (connection.readyState === WebSocket.OPEN) connection.send(JSON.stringify({ type: "ping" }))
        }, 20_000)
      }
      connection.onmessage = ({ data }) => {
        if (closed) return
        const message = JSON.parse(data as string) as Frame
        const state = useRoomState.getState()
        switch (message.type) {
          case "room.snapshot":
            useRoomState.setState({ room: message.state, seq: message.asOfSeq, waitingFor: null })
            break
          case "sync.complete":
            attempt = 0
            useRoomState.setState({ online: true, clockOffset: Date.parse(message.serverTime) - Date.now() })
            if (pending.current) connection.send(JSON.stringify(pending.current))
            break
          case "pong":
            useRoomState.setState({ clockOffset: Date.parse(message.serverTime) - Date.now() })
            break
          case "room.event": {
            if (state.seq === null || state.room === null || BigInt(message.seq) > BigInt(state.seq) + 1n) {
              connection.close()
              return
            }
            if (BigInt(message.seq) <= BigInt(state.seq)) return
            const waitingFor = state.waitingFor && BigInt(message.seq) < BigInt(state.waitingFor)
              ? state.waitingFor : null
            useRoomState.setState({
              room: applyEvent(state.room, message), seq: message.seq, waitingFor,
              feedback: message.eventType === "member.joined" ? state.feedback : "",
            })
            break
          }
          case "command.result":
            if (pending.current?.commandId !== message.commandId) return
            pending.current = null
            sessionStorage.removeItem(key!)
            useRoomState.setState({
              pending: false,
              waitingFor: message.eventSeq && state.seq && BigInt(message.eventSeq) > BigInt(state.seq)
                ? message.eventSeq : null,
              feedback: message.status === "accepted" ? "Bid accepted." : bidErrors[message.code ?? ""] ?? "Bid rejected.",
            })
        }
      }
      connection.onclose = event => {
        window.clearInterval(heartbeat)
        if (closed) return
        useRoomState.setState({ online: false })
        if (attempt >= 10 || event.code === 1008) {
          useRoomState.setState({ feedback: "Connection unavailable. Reload to reconnect." })
          return
        }
        timer = window.setTimeout(open, Math.min(800 * 2 ** attempt++, 10_000) + Math.random() * 300)
      }
    }

    open()
    return () => {
      closed = true
      window.clearTimeout(timer)
      window.clearInterval(heartbeat)
      socket.current?.close()
      socket.current = null
      pending.current = null
    }
  }, [roomId, active, key])

  function bid() {
    const state = useRoomState.getState()
    const lot = state.room?.lot
    const connection = socket.current
    if (!key || !lot || lot.closed || !state.online || pending.current || state.waitingFor
        || !connection || connection.readyState !== WebSocket.OPEN) return
    if (Date.now() + state.clockOffset >= Date.parse(lot.deadlineAt)) return

    const command: Bid = {
      type: "bid.place", commandId: crypto.randomUUID(), lotId: lot.id, amountMinor: lot.nextBidMinor,
    }
    sessionStorage.setItem(key, JSON.stringify(command))
    pending.current = command
    useRoomState.setState({ pending: true, feedback: "Submitting bid…" })
    connection.send(JSON.stringify(command))
  }

  return { bid }
}
