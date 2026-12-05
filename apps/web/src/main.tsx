import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { api, ApiError, mutation, type Config, type Edition, type Lobby, type Session } from "./api"
import { useAuctionRoom, useRoomState } from "./room"
import "./style.css"

const price = new Intl.NumberFormat("en-IN")

function credits(value: string) {
  return price.format(BigInt(value)) + " credits"
}

function getRoomId() {
  return new URLSearchParams(location.search).get("room")
}

function clearPending() {
  for (const key of Object.keys(sessionStorage)) {
    if (key.startsWith("auctionarena.pending.")) sessionStorage.removeItem(key)
  }
}

function App() {
  const [config, setConfig] = useState<Config | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const [edition, setEdition] = useState<Edition | null>(null)
  const [lobbies, setLobbies] = useState<Lobby[]>([])
  const [roomId, setRoomId] = useState(getRoomId)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [now, setNow] = useState(Date.now())
  const { bid } = useAuctionRoom(roomId, Boolean(session))
  const room = useRoomState(state => state.room)
  const online = useRoomState(state => state.online)
  const feedback = useRoomState(state => state.feedback)
  const pending = useRoomState(state => state.pending || state.waitingFor !== null)
  const clockOffset = useRoomState(state => state.clockOffset)

  useEffect(() => {
    api<Config>("/api/v1/config").then(setConfig).catch(report)
    api<Session>("/api/v1/session").then(setSession).catch(err => {
      if (!(err instanceof ApiError) || err.status !== 401) report(err)
    })
    const pop = () => setRoomId(getRoomId())
    window.addEventListener("popstate", pop)
    return () => window.removeEventListener("popstate", pop)
  }, [])

  useEffect(() => {
    if (!session || roomId) return
    api<{ editions: Edition[] }>("/api/v1/editions")
      .then(result => setEdition(result.editions[0] ?? null)).catch(report)
    void refresh()
  }, [session, roomId])

  const deadline = room?.lot?.deadlineAt
  useEffect(() => {
    if (!deadline || room?.status !== "ACTIVE") return
    const timer = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(timer)
  }, [deadline, room?.status])

  function navigate(id: string | null) {
    const url = new URL(location.href)
    if (id) url.searchParams.set("room", id)
    else url.searchParams.delete("room")
    history.pushState(null, "", url)
    setRoomId(id)
  }

  function report(reason: unknown) {
    setError(reason instanceof Error ? reason.message : "The request could not be completed.")
  }

  async function refresh() {
    try {
      const response = await api<{ rooms: Lobby[] }>("/api/v1/rooms")
      setLobbies(response.rooms)
    } catch (err) {
      report(err)
    }
  }

  async function run(operation: () => Promise<void>) {
    setError("")
    setBusy(true)
    try {
      await operation()
    } catch (err) {
      report(err)
    } finally {
      setBusy(false)
    }
  }

  const lot = room?.lot
  const remaining = deadline ? Math.max(0, Math.ceil((Date.parse(deadline) - now - clockOffset) / 1000)) : 0
  const leader = room?.seats.find(seat => seat.seat === lot?.leaderSeat)
  const own = room?.seats.find(seat => seat.seat === room.yourSeat)
  const canBid = Boolean(
    online && lot && own && !lot.closed && remaining > 0 && !pending &&
    own.seat !== lot.leaderSeat && BigInt(own.remainingMinor) >= BigInt(lot.nextBidMinor),
  )

  return (
    <div className="shell">
      <header className="topbar">
        <button className="brand" onClick={() => { setError(""); navigate(null) }} aria-label="AuctionArena lobby">
          <span className="brand-mark" aria-hidden="true">A</span><span>AuctionArena</span>
        </button>
        {session && (
          <div className="account">
            <span>{session.account.name}</span>
            <button className="secondary compact" disabled={busy} onClick={() => void run(async () => {
              await api("/auth/logout", mutation(session.csrfToken))
              clearPending()
              setSession(null)
              navigate(null)
            })}>Sign out</button>
          </div>
        )}
      </header>
      <main>
        {error && <p className="alert" role="alert">{error}</p>}
        {!session ? (
          <section className="intro panel">
            <h1>Enter the auction room</h1>
            <p>Try a practice auction with a fictional player and simulated credits.</p>
            <div className="actions">
              {config?.githubSignIn && <a className="primary" href="/auth/login">Continue with GitHub</a>}
              {config?.localSignIn && (["amber", "indigo"] as const).map(player => (
                <button key={player} className={player === "amber" ? "primary" : "secondary"}
                  disabled={busy} onClick={() => void run(async () => {
                    clearPending()
                    await api("/auth/local", { method: "POST", headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ player }) })
                    setSession(await api<Session>("/api/v1/session"))
                  })}>Play as {player === "amber" ? "Amber" : "Indigo"}</button>
              ))}
              {config && !config.githubSignIn && !config.localSignIn && <p>Sign-in is currently unavailable.</p>}
              {!config && !error && <p role="status">Starting AuctionArena…</p>}
            </div>
          </section>
        ) : !roomId ? (
          <>
            <section className="intro panel">
              <h1>Practice lobby</h1>
              <p>Open a room for one practice lot, or join another bidder before the auction starts.</p>
              <button className="primary" disabled={!edition || busy} onClick={() => void run(async () => {
                const created = await api<{ roomId: string }>("/api/v1/rooms", mutation(session.csrfToken, { editionId: edition?.id }))
                navigate(created.roomId)
              })}>Create practice room</button>
            </section>
            <section className="panel room-list">
              <div className="section-head"><h2>Open rooms</h2><button className="secondary compact" onClick={() => void refresh()}>Refresh</button></div>
              {lobbies.length === 0 ? <p>No rooms are open yet.</p> : lobbies.map(item => (
                <div className="room-row" key={item.roomId}>
                  <div><strong>{item.edition}</strong><p>{item.freeSeats} open {item.freeSeats === 1 ? "seat" : "seats"}</p></div>
                  <button className="secondary" disabled={busy} onClick={() => void run(async () => {
                    await api("/api/v1/rooms/" + item.roomId + "/join", mutation(session.csrfToken))
                    navigate(item.roomId)
                  })}>Join room</button>
                </div>
              ))}
            </section>
          </>
        ) : (
          <>
            <div className="room-heading">
              <div><button className="back" onClick={() => { setError(""); navigate(null) }}>← Lobby</button>
                <h1>Auction room</h1></div>
              <span className={online ? "connection connected" : "connection"} role="status">
                {online ? "Connected" : "Connecting…"}
              </span>
            </div>
            {room && (
              <div className="auction-grid">
                <section className="panel live-lot">
                  {lot ? (
                    <>
                      <div className="section-head land">
                        <div><p className="role">{lot.role}</p><h2>{lot.athlete}</h2></div>
                        <span className="timer" aria-label={lot.closed ? "Lot closed" : "Seconds remaining"}>
                          {lot.closed ? "Closed" : remaining + "s"}
                        </span>
                      </div>
                      <dl className="price-grid">
                        <div><dt>{lot.leaderMinor ? "Leading bid" : "Reserve"}</dt>
                          <dd>{credits(lot.leaderMinor ?? lot.reserveMinor)}</dd></div>
                        <div><dt>{lot.closed ? "Winner" : "Leader"}</dt><dd>{leader?.name ?? "—"}</dd></div>
                      </dl>
                      {!lot.closed && (
                        <button className="primary bid" disabled={!canBid} onClick={bid}>
                          {pending ? "Confirming bid…" : "Bid " + credits(lot.nextBidMinor)}
                        </button>
                      )}
                      <p className="feedback" role="status">{feedback || (lot.closed && !leader ? "Lot unsold." : "")}</p>
                    </>
                  ) : (
                    <>
                      <h2>Waiting to start</h2>
                      <p>Share the room link before the host opens the practice lot.</p>
                      <div className="actions">
                        <button className="secondary" onClick={() => void run(async () => {
                          await navigator.clipboard.writeText(location.href)
                          useRoomState.setState({ feedback: "Room link copied." })
                        })}>Copy room link</button>
                        {room.isHost && <button className="primary" disabled={!online || busy} onClick={() => void run(async () => {
                          await api("/api/v1/rooms/" + roomId + "/start", mutation(session.csrfToken))
                        })}>Open practice lot</button>}
                      </div>
                      <p className="feedback" role="status">{feedback}</p>
                    </>
                  )}
                </section>
                <aside className="panel seats">
                  <h2>Bidder purses</h2>
                  {room.seats.map(seat => (
                    <div className="room-row" key={seat.seat}>
                      <strong>{seat.name}{seat.seat === room.yourSeat ? " (you)" : ""}</strong>
                      <span>{credits(seat.remainingMinor)}</span>
                    </div>
                  ))}
                  <p className="edition">{room.edition} · Fictional data</p>
                </aside>
              </div>
            )}
            {!room && <section className="panel"><h2>Loading room</h2>
              <p>{feedback || "Connecting to live auction state…"}</p>
              <button className="secondary" disabled={busy} onClick={() => void run(async () => {
                await api("/api/v1/rooms/" + roomId + "/join", mutation(session.csrfToken))
                location.reload()
              })}>Join with this link</button>
            </section>}
          </>
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById("root")!).render(<App />)
