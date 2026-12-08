import { useEffect, useState } from "react"
import { api, ApiError, mutation, type InviteLookup, type Lobby, type SoloRoom } from "./api"
import { PrivateRoomList } from "./privateRooms"
import { rupees } from "./season"

interface PublicAuctions {
  rooms: Lobby[]
  mine: SoloRoom[]
}

export function PublicLobbyList({ csrf, openRoom }: { csrf: string; openRoom: (id: string) => void }) {
  const [index, setIndex] = useState<PublicAuctions>()
  const [preview, setPreview] = useState<(Extract<InviteLookup, { teams: unknown }> & { id: string })>()
  const [team, setTeam] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  async function load() {
    setIndex(await api<PublicAuctions>("/api/v1/public-auctions"))
  }

  async function run(operation: () => Promise<void>) {
    if (busy) return
    setError("")
    setBusy(true)
    try {
      await operation()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Public auctions are temporarily unavailable.")
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { void run(load) }, [])

  async function lookup(id: string) {
    const response = await api<InviteLookup>("/api/v1/public-auctions/" + id)
    if ("roomId" in response) {
      openRoom(response.roomId)
      return
    }
    setPreview({ ...response, id })
    setTeam(response.teams[0]?.code ?? "")
  }

  const browse = (id: string) => void run(async () => {
    setPreview(undefined)
    await lookup(id)
  })

  function join() {
    if (!preview) return
    const id = preview.id
    void run(async () => {
      try {
        const joined = await api<{roomId: string}>("/api/v1/public-auctions/" + id + "/join",
          mutation(csrf, {teamCode: team}))
        openRoom(joined.roomId)
      } catch (reason) {
        if (reason instanceof ApiError && reason.status === 409) {
          setPreview(undefined)
          await load()
          if (reason.code === "TEAM_TAKEN") await lookup(id)
        }
        throw reason
      }
    })
  }

  return <>
    <section className="panel room-list private-join" id="public-auctions">
      <div className="section-head">
        <h2>Public IPL auctions</h2>
        <button className="secondary compact" disabled={busy} onClick={() => void run(load)}>Refresh</button>
      </div>
      <p>Join an open room and claim a franchise. The host starts and bots fill the remaining teams.</p>
      {error && <p className="alert" role="alert">{error}</p>}
      {!index && !error && <p role="status">Loading public auctions…</p>}
      {index?.rooms.length === 0 && <p>No public IPL rooms are open.</p>}
      {index?.rooms.map(room => <div className="room-row" key={room.roomId}>
        <div><strong>{room.edition}</strong><p>{room.freeSeats} franchise{room.freeSeats === 1 ? "" : "s"} open</p></div>
        <button className="secondary compact" disabled={busy} onClick={() => browse(room.roomId)}
          aria-expanded={preview?.id === room.roomId}>Choose team</button>
      </div>)}
      {preview && <form onSubmit={event => { event.preventDefault(); join() }}>
        <label htmlFor="public-franchise">{preview.edition} · Available franchises</label>
        {preview.teams.length ? <>
          <select id="public-franchise" value={team} onChange={event => setTeam(event.target.value)} disabled={busy}>
            {preview.teams.map(option => <option key={option.code} value={option.code}>
              {option.name} · {rupees(option.purse)}
            </option>)}
          </select>
          <button className="primary" disabled={busy || !team}>Join as {team}</button>
        </> : <p>All franchises have been claimed.</p>}
      </form>}
    </section>
    <PrivateRoomList rooms={index?.mine ?? []} publicRooms openRoom={openRoom}/>
  </>
}
