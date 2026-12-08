import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { api, ApiError, mutation, type Config, type Edition, type Lobby, type Session, type SoloRoom } from "./api"
import { useAuctionRoom, useRoomState } from "./room"
import "./style.css"
import { InviteLobby, PrivateJoinPanel, PrivateRoomList } from "./privateRooms"
import { PublicLobbyList } from "./publicRooms"
import { OverallStats, PlayerStyle, SquadExplorer, StrengthResults } from "./squads"
import { Guide, Nominations, Recent, Roster, SeasonHero, SeasonPicker, rupees } from "./season"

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
  const [editions, setEditions] = useState<Edition[]>([])
  const [seasonChoice, setSeasonChoice] = useState<string>()
  const [soloRooms, setSoloRooms] = useState<SoloRoom[]>([])
  const [privateRooms, setPrivateRooms] = useState<SoloRoom[]>([])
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
    async function enter() {
      const options = await api<Config>("/api/v1/config")
      setConfig(options)
      try {
        setSession(await api<Session>("/api/v1/session"))
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 401) throw err
        if (!options.guestAccess) return
        const openGuestSession = () => api("/auth/guest", { method: "POST" })
        if (navigator.locks) await navigator.locks.request("auctionarena.guest", openGuestSession)
        else await openGuestSession()
        setSession(await api<Session>("/api/v1/session"))
      }
    }
    void enter().catch(report)
    const pop = () => setRoomId(getRoomId())
    window.addEventListener("popstate", pop)
    return () => window.removeEventListener("popstate", pop)
  }, [])

  useEffect(() => {
    if (!session || roomId) return
    api<{ editions: Edition[] }>("/api/v1/editions")
      .then(result => setEditions(result.editions)).catch(report)
    api<{ rooms: SoloRoom[] }>("/api/v1/solo-rooms")
      .then(result => setSoloRooms(result.rooms)).catch(report)
    api<{ rooms: SoloRoom[] }>("/api/v1/private-rooms")
      .then(result => setPrivateRooms(result.rooms)).catch(report)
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
    url.hash = ""
    url.searchParams.delete("invite")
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
  const practice = editions.find(edition => edition.mode === "multiplayer")
  const soloEditions = editions.filter(edition => edition.mode === "solo")
  const seasons = soloEditions.filter(edition => edition.teams?.length)
    .sort((a, b) => (b.asOf ?? "").localeCompare(a.asOf ?? "") || Number(Boolean(b.scored)) - Number(Boolean(a.scored)) ||
      (b.classifiedRetained ?? 0) - (a.classifiedRetained ?? 0))
    .filter((edition, index, all) => index === all.findIndex(other => other.label === edition.label))
  const squad = own?.squad ?? []
  const selectedSeason = seasons.find(edition => edition.id === seasonChoice) ?? seasons.find(e => e.variant !== "fresh") ?? seasons[0]
  const season = room?.unit === "INR_LAKH"
  const money = season ? rupees : credits
  const overseas = squad.filter(p => p.overseas).length
  const overseasOpen = Math.max(0, (room?.overseasLimit ?? 0) - overseas)
  const liveBid = Boolean(season && room?.status === "ACTIVE" && !room.pendingRound && lot && !lot.closed)
  const bidBlock = room && lot && own && !lot.closed && own.seat !== lot.leaderSeat
    ? squad.length >= room.maxRoster ? "Your squad is full."
      : lot.overseas && room.overseasLimit !== undefined && overseas >= room.overseasLimit ? "Overseas limit reached (" + overseas + "/" + room.overseasLimit + ")."
      : squad.filter(player => player.role === lot.role).length >= room.roleLimit ? "You’ve filled this role’s quota."
      : BigInt(own.remainingMinor) < BigInt(lot.nextBidMinor) +
          BigInt(Math.max(0, room.minRoster - squad.length - 1)) * BigInt(room.minReserveMinor)
        ? "Your purse must cover the bid and the minimum cost of filling your squad." : ""
    : ""
  const canBid = Boolean(
    online && lot && own && !lot.closed && remaining > 0 && !pending &&
    own.seat !== lot.leaderSeat && !bidBlock,
  )

  const bidLabel = lot && (pending ? "Confirming bid…" : !online ? "Reconnecting…" :
    leader === own && own ? "You’re leading" : remaining === 0 ? "Awaiting result…" : "Bid " + money(lot.nextBidMinor))

  function create(editionId: string, teamCode?: string, access?: "private" | "public") {
    if (!session) return
    void run(async () => {
      const created = await api<{ roomId: string }>("/api/v1/rooms", mutation(session.csrfToken, { editionId, teamCode, private: access === "private", public: access === "public" }))
      navigate(created.roomId)
    })
  }

  return (
    <div className={liveBid ? "shell has-live-bid" : "shell"}>
      <header className="topbar">
        <button className="brand" onClick={() => { setError(""); navigate(null) }} aria-label="Build Your Team lobby">
          <span className="brand-mark" aria-hidden="true">B</span><span>Build Your Team</span>
        </button>
        {session && (
          <div className="account">
            <span>{session.account.name}</span>
            {!config?.guestAccess && <button className="secondary compact" disabled={busy} onClick={() => void run(async () => {
              await api("/auth/logout", mutation(session.csrfToken))
              clearPending()
              setSession(null)
              navigate(null)
            })}>Sign out</button>}
          </div>
        )}
      </header>
      <main>
        {error && <p className="alert" role="alert">{error}</p>}
        {!session ? (
          <section className="panel season sign-in-panel">
            <SeasonHero label="Enter the auction room"/>
            <p>Manage a squad against nine bots, or practise bidding with a friend.</p>
            <div className="actions">
              {config?.githubSignIn && <a className="primary" href="/auth/login">Continue with GitHub</a>}
              {config?.localSignIn && (["amber", "indigo", "guest"] as const).map(player => (
                <button key={player} className={player === "amber" ? "primary" : "secondary"}
                  disabled={busy} onClick={() => void run(async () => {
                    clearPending()
                    await api("/auth/local", { method: "POST", headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ player }) })
                    setSession(await api<Session>("/api/v1/session"))
                  })}>{player === "guest" ? "Play as a guest" : player === "amber" ? "Play as Amber" : "Play as Indigo"}</button>
              ))}
              {config && !config.guestAccess && !config.githubSignIn && !config.localSignIn && <p>Sign-in is currently unavailable.</p>}
              {(!config || config.guestAccess) && !error && <p role="status">Starting Build Your Team…</p>}
            </div>
          </section>
        ) : !roomId ? (
          <>
            <div className="join-shortcut"><a className="squads-link" href="#public-auctions">Find public rooms ↓</a>
              <a className="squads-link" href="#join-private">Join with a room code ↓</a></div>
            {seasons.length > 1 && <nav className="auction-formats" aria-label="Choose an IPL auction">
              {[...seasons].sort((a, b) => Number(a.variant === "fresh") - Number(b.variant === "fresh")).map(e =>
                <button className="secondary" key={e.id} aria-pressed={selectedSeason?.id === e.id}
                  onClick={() => setSeasonChoice(e.id)}>
                  <strong>{e.source === "cricsheet-2026" ? e.label : e.variant === "fresh" ? "IPL Auction" : "IPL 2027 Mini Auction"}</strong>
                  <span>{e.source === "cricsheet-2026" ? "202 real players · Simulated base prices" : e.variant === "fresh" ? "Mega auction · ₹120 cr each" : "Real retentions and purses"}</span>
                </button>)}
            </nav>}
            {selectedSeason && <SeasonPicker key={selectedSeason.id} edition={selectedSeason} busy={busy} choose={create}/>}
            <PublicLobbyList csrf={session.csrfToken} openRoom={navigate}/>
            <PrivateJoinPanel csrf={session.csrfToken} openRoom={navigate}/>
            <PrivateRoomList rooms={privateRooms} openRoom={navigate}/>
            <section className="intro panel">
              <h2>Fictional solo auctions</h2>
              <p>Build a squad against nine bots using fictional players and simulated credits.</p>
              <div className="solo-choices">
                {soloEditions.filter(e => !e.teams?.length).map(edition => <div key={edition.id} className="solo-option">
                  <h2>{edition.label}</h2>
                  <p>Squad target {edition.minRoster} · Limit {edition.maxRoster} players</p>
                  <button className="primary" disabled={busy} onClick={() => create(edition.id)}>
                    Choose {edition.label}
                  </button>
                </div>)}
              </div>
            </section>
            {soloRooms.length > 0 && <section className="panel room-list">
              <h2>Your solo auctions</h2>
              {soloRooms.map(item => <div className="room-row" key={item.roomId}>
                <strong>{item.edition}{item.teamCode && " · " + item.teamCode}</strong>
                <button className="secondary compact" onClick={() => navigate(item.roomId)}>
                  {item.status === "COMPLETE" ? "View results" : "Resume auction"}
                </button>
              </div>)}
            </section>}
            <section className="panel room-list">
              <div className="section-head"><h2>Practice rooms</h2><button className="secondary compact" onClick={() => void refresh()}>Refresh</button></div>
              {practice && <button className="secondary practice-button" disabled={busy}
                onClick={() => create(practice.id)}>Create practice room</button>}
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
                <h1>{room?.status === "COMPLETE" && room.mode === "solo" ? "Squad results" : room?.privateRoom && room.status === "LOBBY" ? "Private auction" : room?.publicRoom && room.status === "LOBBY" ? "Public auction" : "Auction room"}</h1></div>
              <span className={online ? "connection connected" : "connection"} role="status">
                {online ? "Connected" : "Connecting…"}
              </span>
            </div>
            {room && (
              <div className="auction-grid">
                <section className="panel live-lot" id="auction-lot">
                  {season && <div className="room-quick"><a className="squads-link" href="#room-squads">View all squads ↓</a></div>}
                  {season && own && <div className="my-team franchise-accent" data-franchise={own.name}>
                    <strong>{own.name} · {money(own.remainingMinor)} left</strong>
                    <span>{squad.length}/{room.maxRoster} squad · {overseas}/{room.overseasLimit} overseas</span>
                    <span>{overseasOpen === 0 ? "Overseas places full" : overseasOpen + " overseas " + (overseasOpen === 1 ? "place" : "places") + " left"}</span>
                  </div>}
                  {room.pendingRound ? <Nominations key={room.pendingRound} stage={room.pendingRound}
                    candidates={room.candidates ?? []} busy={busy || !online}
                    multiplayer={room.privateRoom || room.publicRoom} canStart={room.isHost} submitted={room.nominatedSeats?.length}
                    saved={room.nominatedSeats?.includes(room.yourSeat)}
                    submit={positions => void run(async () => {
                      await api("/api/v1/rooms/" + roomId + "/nominations",
                        mutation(session.csrfToken, { stage: room.pendingRound, positions }))
                    })}/> : room.status === "COMPLETE" && room.mode === "solo" ? (
                    <div className="result-summary">
                      {room.results ? <StrengthResults results={room.results} own={room.yourSeat}/> : <>
                      <h2>{season ? (squad.length < room.minRoster ? "Squad below IPL minimum" :
                        squad.length > room.maxRoster || overseas > (room.overseasLimit ?? 0) ? "Squad over IPL limit" : "Squad meets IPL limits") :
                        squad.length >= room.minRoster ? "Squad target reached" : "Squad target missed"}</h2>
                      <p>{squad.length} players · {season ? "Minimum " : "Target "}{room.minRoster}{season &&
                        " · " + overseas + "/" + room.overseasLimit + " overseas"} · {money(own?.remainingMinor ?? "0")} left</p>
                      <Roster players={squad} money={money}/></>}
                      <button className="secondary" onClick={() => navigate(null)}>Back to lobby</button>
                    </div>
                  ) : lot ? (
                    <>
                      {room.mode === "solo" && <p className="lot-count">{season && room.edition + " · " + room.stage + " · "}Lot {lot.position} of {room.lotCount}</p>}
                      <div className="section-head land">
                        <div><p className="role">{lot.role}{lot.rating ? " · Rating " + lot.rating : ""}</p><h2>{lot.athlete}</h2></div>
                        <span className="timer" aria-label={lot.closed ? "Lot closed" : "Seconds remaining"}>
                          {lot.closed ? "Closed" : remaining + "s"}
                        </span>
                      </div>
                      {season && <p className="edition">{[
                        lot.country,
                        room.source === "cricsheet-2026" ? lot.category : lot.overseas ? "Overseas" : "Indian",
                        lot.setCode ? "Set " + lot.setCode : undefined,
                        (room.source === "cricsheet-2026" ? "Simulated base price " : "Base ") + money(lot.reserveMinor),
                      ].filter(Boolean).join(" · ")}</p>}
                      <dl className="price-grid">
                        <div><dt>{lot.leaderMinor ? "Leading bid" : room.source === "cricsheet-2026" ? "Simulated reserve" : "Reserve"}</dt>
                          <dd>{money(lot.leaderMinor ?? lot.reserveMinor)}</dd></div>
                        <div><dt>{lot.closed ? "Winner" : "Leader"}</dt><dd className="franchise-code" data-franchise={leader?.franchise ? leader.name : undefined}>{leader?.name ?? "—"}</dd></div>
                      </dl>
                      {!lot.closed && (
                        <div className={season ? "bid-dock" : undefined}>
                          {season && <div className="bid-context">
                            <strong>{lot.athlete}</strong>
                            <a className="squads-link" href="#room-squads">Squads</a>
                            <span aria-hidden="true" className={remaining <= 5 ? "dock-clock clock-low" : "dock-clock"}>{remaining}s</span>
                          </div>}
                          <button className="primary bid" disabled={!canBid} onClick={bid}>
                            {bidLabel}
                          </button>
                          {season && bidBlock && <p className="dock-restriction">{bidBlock}</p>}
                        </div>
                      )}
                      <p className={liveBid && bidBlock ? "feedback inline-restriction" : "feedback"} role="status">{lot.closed && room.nextLotAt
                        ? (leader ? leader.name + " signed this player. Next lot opening…" : "Unsold. Next lot opening…")
                        : !lot.closed && own && leader === own ? "You’re leading." : bidBlock || feedback || (lot.closed && !leader ? "Lot unsold." : "")}</p>
                      {season && <details className="guide player-form" open={lot.closed}>
                        <summary>Player profile and T20 form</summary>
                        <p className="edition">{[lot.category, lot.iplMatches != null ? lot.iplMatches + " IPL matches listed" : null].filter(Boolean).join(" · ")}</p>
                        <PlayerStyle player={lot}/>
                        {lot.priorTeams?.length ? <p className="edition">2026 squads · {lot.priorTeams.join(", ")}</p> : null}
                        {lot.reserveSource && <p className="edition">Base price source · {lot.reserveSource}</p>}
                        {lot.overall !== undefined && <OverallStats player={lot}/>}
                        <Recent form={lot.form}/>
                      </details>}
                    </>
                  ) : (
                    <>
                      {(room.privateRoom || room.publicRoom) ? <InviteLobby publicRoom={room.publicRoom} code={room.joinCode} seats={room.seats} own={room.yourSeat} host={room.isHost}/> : <>
                      <h2>{season ? own?.franchise : "Waiting to start"}</h2>
                      {season && <p>{room.edition} simulation · {room.variant === "fresh" ? "All teams start with empty squads." : "Inspect retained squads below."} The clock keeps running when you leave.</p>}
                      <p>{room.mode === "solo"
                        ? "Nine bots are seated. Build a squad of " + room.minRoster + "–" + room.maxRoster + " players."
                        : "Share the room link before the host opens the practice lot."}</p></>}
                      <div className="actions">
                        {room.mode !== "solo" && <button className="secondary" onClick={() => void run(async () => {
                          await navigator.clipboard.writeText(location.href)
                          useRoomState.setState({ feedback: "Room link copied." })
                        })}>Copy room link</button>}
                        {room.isHost && <button className="primary" disabled={!online || busy} onClick={() => void run(async () => {
                          await api("/api/v1/rooms/" + roomId + "/start", mutation(session.csrfToken))
                        })}>{room.privateRoom ? "Start private auction" : room.publicRoom ? "Start public auction" : room.mode === "solo" ? "Start solo auction" : "Open practice lot"}</button>}
                      </div>
                      <p className="feedback" role="status">{feedback}</p>
                    </>
                  )}
                </section>
                <aside className="panel seats" id="room-squads">
                  <h2>{room.mode === "solo" ? "Squads and purses" : "Bidder purses"}</h2>
                  {season ? <SquadExplorer key={room.roomId} seats={room.seats} own={room.yourSeat}
                    overseasLimit={room.overseasLimit} maxRoster={room.maxRoster} complete={room.status === "COMPLETE"}/> : room.seats.map(seat => room.mode === "solo" ? (
                    <details className="squad" key={seat.seat}>
                      <summary>
                        <span><strong>{seat.name}</strong>{seat.bot ? <small className="bot-label">Bot</small> : " (you)"}</span>
                        <span>{(seat.squad ?? []).length} / {room.maxRoster} · {money(seat.remainingMinor)}</span>
                      </summary>
                      <Roster players={seat.squad ?? []} money={money}/>
                    </details>
                  ) : (
                    <div className="room-row" key={seat.seat}>
                      <strong>{seat.name}{seat.seat === room.yourSeat ? " (you)" : ""}</strong>
                      <span>{money(seat.remainingMinor)}</span>
                    </div>
                  ))}
                  <p className="edition">{room.edition} · {season ? "Simulation · OS means overseas" : "Fictional data"}</p>
                  {season && <Guide date={room.asOf} fresh={room.variant === "fresh"} cricsheet={room.source === "cricsheet-2026"}/>}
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
