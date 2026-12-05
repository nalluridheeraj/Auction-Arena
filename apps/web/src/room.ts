import { useEffect, useRef } from "react"
import { create } from "zustand"

export interface Seat {
  seat: number
  name: string
  remainingMinor: string
}

interface Lot {
  id: string
  athlete: string
  role: string
  reserveMinor: string
  nextBidMinor: string
  leaderSeat: number | null
  leaderMinor: string | null
  deadlineAt: string
  closed: boolean
}

interface Room {
  roomId: string
  status: "LOBBY" | "ACTIVE" | "COMPLETE"
  edition: string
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
  | { eventType: "room.started"; data: { lot: Lot } }
  | { eventType: "bid.accepted"; data: { leaderSeat: number; amountMinor: string; nextBidMinor: string } }
  | { eventType: "lot.closed"; data: { winnerSeat?: number; remainingMinor?: string } }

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
      return { ...room, seats: [...room.seats, event.data] }
    case "room.started":
      return { ...room, status: "ACTIVE", lot: event.data.lot }
    case "bid.accepted":
      return room.lot ? { ...room, lot: {
        ...room.lot, leaderSeat: event.data.leaderSeat, leaderMinor: event.data.amountMinor,
        nextBidMinor: event.data.nextBidMinor,
      } } : room
    case "lot.closed":
      return {
        ...room, status: "COMPLETE", lot: room.lot ? { ...room.lot, closed: true } : null,
        seats: room.seats.map(seat => seat.seat === event.data.winnerSeat && event.data.remainingMinor
          ? { ...seat, remainingMinor: event.data.remainingMinor } : seat),
      }
  }
}

const bidErrors: Record<string, string> = {
  BID_TOO_LOW: "Another bid changed the price.",
  ALREADY_LEADING: "Your bid already leads.",
  BID_CLOSED: "This lot has closed.",
  LOT_MISMATCH: "This lot is no longer active.",
  INSUFFICIENT_BUDGET: "This bid exceeds your remaining purse.",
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
            useRoomState.setState({ room: applyEvent(state.room, message), seq: message.seq, waitingFor })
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
