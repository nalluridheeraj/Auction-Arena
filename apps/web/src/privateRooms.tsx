import { useEffect, useRef, useState } from "react"
import { api, ApiError, mutation, type InviteLookup, type SoloRoom } from "./api"
import type { Seat } from "./room"
import { rupees } from "./season"
import "./privateRooms.css"

export function PrivateJoinPanel({ csrf, openRoom }: {
  csrf: string; openRoom: (id: string) => void
}) {
  const [code, setCode] = useState(() => {
    const invite = new URLSearchParams(location.search).get("invite")?.toUpperCase() ?? ""
    return /^[2-9A-HJ-KM-NP-Z]{8}$/.test(invite) ? invite : ""
  })
  const [preview, setPreview] = useState<Extract<InviteLookup, { teams: unknown }> | null>(null)
  const [team, setTeam] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const joinPanel = useRef<HTMLElement>(null)
  useEffect(() => {
    if (location.hash === "#join-private") joinPanel.current?.scrollIntoView()
  }, [])

  async function lookup() {
    const response = await api<InviteLookup>("/api/v1/private-rooms/lookup", mutation(csrf, {code}))
    if ("roomId" in response) {
      openRoom(response.roomId)
    } else {
      setPreview(response)
      setTeam(response.teams[0]?.code ?? "")
    }
  }

  async function submit() {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      if (!preview) await lookup()
      else {
        const joined = await api<{ roomId: string }>("/api/v1/private-rooms/join",
          mutation(csrf, { code, teamCode: team }))
        openRoom(joined.roomId)
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The room is temporarily unavailable.")
      if (preview && reason instanceof ApiError && reason.status === 409) {
        setPreview(null)
        try { await lookup() } catch { /* The original error remains visible. */ }
      }
    } finally {
      setBusy(false)
    }
  }

  return <section className="panel private-join" id="join-private" ref={joinPanel}>
    <div>
      <h2>Join a private IPL auction</h2>
      <p>Use the room code from your host to find the auction and claim a franchise.</p>
    </div>
    <form onSubmit={event => { event.preventDefault(); void submit() }}>
      <label htmlFor="invite-code">Room code</label>
      <div className="invite-field">
        <input id="invite-code" value={code} disabled={busy} maxLength={8} autoComplete="off" autoCapitalize="characters"
          spellCheck={false} placeholder="8 characters"
          onChange={event => {
            setCode(event.target.value.toUpperCase().replace(/[^2-9A-HJ-KM-NP-Z]/g, ""))
            setPreview(null)
            setError("")
          }}/>
        {!preview && <button className="secondary" disabled={busy || code.length !== 8}>Find room</button>}
      </div>
      {preview && <>
        <label htmlFor="invite-team">Available franchises · {preview.edition}</label>
        {preview.teams.length > 0 ? <>
          <select id="invite-team" value={team} disabled={busy} onChange={event => setTeam(event.target.value)}>
            {preview.teams.map(franchise => <option key={franchise.code} value={franchise.code}>
              {franchise.name} · {rupees(franchise.purse)}
            </option>)}
          </select>
          <button className="primary" disabled={busy || !team}>Join as {team}</button>
        </> : <p role="status">All franchises have been claimed.</p>}
      </>}
      {error && <p className="alert" role="alert">{error}</p>}
    </form>
  </section>
}

export function PrivateRoomList({ rooms, openRoom, publicRooms = false }: {
  rooms: SoloRoom[]; openRoom: (id: string) => void; publicRooms?: boolean
}) {
  if (!rooms.length) return null
  return <section className="panel room-list">
    <h2>{publicRooms ? "Your public auctions" : "Your private auctions"}</h2>
    {rooms.map(room => <div className="room-row" key={room.roomId}>
      <div><strong>{room.edition} · {room.teamCode}</strong>
        <p>{room.status === "LOBBY" ? "Waiting to start" : room.status === "ACTIVE" ? "In progress" : "Complete"}</p>
      </div>
      <button className="secondary compact" onClick={() => openRoom(room.roomId)}>
        {room.status === "COMPLETE" ? "View results" : "Open room"}
      </button>
    </div>)}
  </section>
}

export function InviteLobby({ code, seats, own, host, publicRoom = false }: {
  code?: string | null; seats: Seat[]; own: number; host: boolean; publicRoom?: boolean
}) {
  const [copied, setCopied] = useState("")
  return <div className="invite-lobby">
    <h2>{publicRoom ? "Public IPL lobby" : "Private IPL lobby"}</h2>
    <p>{host ? (publicRoom ? "Guests can find this room in Public IPL auctions. Start when everyone is ready." : "Share the invite link or room code, then start when your friends are ready.") : "The host starts when everyone is ready."}
      {" "}Bots manage the franchises still open at the start.</p>
    {code && <div className="share-code">
      <div><span>Room code</span><strong>{code}</strong></div>
      <button className="secondary compact" type="button" onClick={() => {
        navigator.clipboard.writeText(code).then(() => setCopied("Code copied."))
          .catch(() => setCopied("Select the room code to copy it manually."))
      }}>Copy code</button>
      <button className="secondary compact" type="button" onClick={() => {
        const invite = new URL(location.pathname, location.origin)
        invite.searchParams.set("invite", code)
        invite.hash = "join-private"
        navigator.clipboard.writeText(invite.href).then(() => setCopied("Invite link copied."))
          .catch(() => setCopied(invite.href))
      }}>Copy invite link</button>
    </div>}
    {copied && <p role="status">{copied}</p>}
    <ul className="lobby-managers" aria-label="Franchise managers">
      {seats.map(seat => <li key={seat.seat}>
        <strong>{seat.name}</strong>
        <span>{seat.bot ? "Open" : (seat.manager ?? "Human") + (seat.seat === own ? " (you)" : "") + (seat.seat === 1 ? " · Host" : "")}</span>
      </li>)}
    </ul>
  </div>
}
