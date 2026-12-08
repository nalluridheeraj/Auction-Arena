import { useState } from "react"
import { api, type Edition } from "./api"
import type { Acquisition, Candidate, Form } from "./room"
import "./season.css"

export function rupees(value: string) {
  const lakh = Number(value)
  return lakh >= 100 ? "₹" + (lakh / 100).toLocaleString("en-IN") + " cr" : "₹" + lakh + " L"
}

export function Guide({ date, fresh = false, cricsheet = false }: { date?: string; fresh?: boolean; cricsheet?: boolean }) {
  if (cricsheet) return <details className="guide">
    <summary>Fresh-squad rules and data</summary>
    <p>Each franchise starts with ₹120 crore and zero players. Build an 18–25 player squad with up to eight overseas slots.
      The auction has no retentions or right to match.</p>
    <p>The pool consists of 202 players named in the match squads for 74 IPL 2026 matches. Prices, lot order and clocks are simulation settings.
      Roles reflect observed match activity. Eligibility uses national-team and Indian domestic match records.
      Players with unverified eligibility use an overseas slot.</p>
    <p>Overall stats use the covered T20 archive through {date}, and recent form uses up to 50 covered matches.
      Build Your Team compiled and calculated the statistics from
      {" "}<a href="https://cricsheet.org/matches/">Cricsheet match data</a> and the
      {" "}<a href="https://cricsheet.org/register/">Cricsheet Register</a> under
      {" "}<a href="https://opendatacommons.org/licenses/by/1-0/">ODC Attribution 1.0</a>.</p>
  </details>
  if (fresh) return <details className="guide">
    <summary>Fresh auction rules and sources</summary>
    <p>Ten teams start with ₹120 cr and zero players. Build an 18–25 player squad with up to eight overseas players.
      The full winning bid leaves the purse. Every franchise can bid and there are no retention rights or fee caps.</p>
    <p>The pool combines the last mega-auction shortlist, the revised IPL 2026 auction list, and 2026 squads including replacements.
      Where available, the most recent published reserve price is used. Squad-only players without a listed reserve open at the
      simulation minimum of ₹30 L. The opening order and clocks are simulation settings.</p>
    <p>T20 stats use covered matches through {date}. After the first 144 players, every remaining name can be nominated.
      The final recall includes available players who went unsold or have yet to be called.</p>
    <p><a href="https://www.iplt20.com/news/article/tata-ipl-2025-player-auction-list-announced">Mega-auction announcement</a>
      {" · "}<a href="https://www.iplt20.com/auction/2026">IPL 2026 auction</a>
      {" · "}<a href="https://www.cricwall.com/ipl/squads/">2026 squads</a>
      {" · "}<a href="https://cricsheet.org/">Cricsheet</a> under <a href="https://opendatacommons.org/licenses/by/1-0/">ODC-By</a></p>
  </details>
  return <details className="guide">
    <summary>IPL auction rules and sources</summary>
    <ul className="rule-list">
      <li><strong>Squad size</strong> · 18–25 players, with at most 8 overseas. Retained and traded players count toward both limits.</li>
      <li><strong>Purse</strong> · Each team starts with its published balance from the ₹130 cr auction purse. A player opens at their listed base price. The full winning bid comes out of the balance.</li>
      <li><strong>Overseas contracts</strong> · The player receives up to ₹18 cr. Any excess goes to the BCCI player welfare fund.</li>
      <li><strong>Mini auction</strong> · No right to match. See the <a href="https://www.iplt20.com/news/article/1-220-players-feature-on-auction-register-for-tata-ipl-2027-player-auction">official squad and purse figures</a>.</li>
    </ul>
    <p><strong>Simulation settings</strong> · Keep ₹30 L for each spot still needed to reach 18.
      Bids rise by ₹5 L below ₹1 cr, ₹10 L below ₹2 cr, ₹20 L below ₹5 cr and ₹25 L thereafter.
      Opening lots run for 16 seconds. A bid leaves at least 6 seconds to respond.</p>
    <p>The <a href="https://www.cricbuzz.com/cricket-news/141156/wiaan-mulder-michael-bracewell-and-32-indians-added-to-ipl-2027-auction-list-cricbuzzcom">reported order</a>
      {" "}calls the first 87 players before accelerated nominations. The app then runs one final recall for unsold and unpresented players.
      The shorter lots run for 9 seconds. Bots can nominate up to four players in the accelerated round and two in the recall.</p>
    <p>Independent simulation using the <a href="https://www.iplt20.com/auction/2027">IPL pre-auction figures</a> reviewed {date}.
      All sales here are simulated. Recent form uses up to 50 covered T20 appearances per player
      from <a href="https://cricsheet.org/">Cricsheet</a> under <a href="https://opendatacommons.org/licenses/by/1-0/">ODC-By</a>.
      Coverage and identity matches vary. A dash means the metric is unavailable.</p>
  </details>
}

export function SeasonHero({ label, date, fresh }: { label: string; date?: string; fresh?: boolean }) {
  return <div className="season-hero">
    <div className="hero-copy">
      <p className="eyebrow">{fresh ? "Fresh squads · IPL 2026 data" : date ? "Mini-auction simulation" : "Cricket auction simulator"}</p>
      <h1>{label}</h1>
      {date && <p className="snapshot-date">{fresh ? "Stats through" : "Pre-auction snapshot ·"} {new Intl.DateTimeFormat("en-IN", {
        day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
      }).format(new Date(date))}</p>}
    </div>
  </div>
}

export function SeasonPicker({ edition, busy, choose }: {
  edition: Edition; busy: boolean; choose: (id: string, code: string, access?: "private" | "public") => void
}) {
  const teams = edition.teams ?? []
  const [code, setCode] = useState(teams[0]?.code)
  const team = teams.find(t => t.code === code)
  const cricsheet = edition.source === "cricsheet-2026"
  if (!team) return null
  return <section className="panel season">
    <div className="season-heading">
      <SeasonHero label={edition.label} date={edition.asOf} fresh={edition.variant === "fresh"}/>
      <dl className="season-totals">
        <div><dt>Franchises</dt><dd>{teams.length}</dd></div>
        <div><dt>{cricsheet ? "Players" : "Shortlisted"}</dt><dd>{edition.poolSize}</dd></div>
        <div><dt>Open spots</dt><dd>{teams.reduce((n, t) => n + edition.maxRoster - t.size, 0)}</dd></div>
      </dl>
    </div>
    <h2>Choose your franchise</h2>
    <div className="franchises">{teams.map(t =>
      <button key={t.code} className="franchise-accent" data-franchise={t.code} aria-pressed={code === t.code} onClick={() => setCode(t.code)}>
        <span className="team-option-line">
          <strong className="team-code">{t.code}</strong>
          <span className="team-purse">{rupees(t.purse)}</span>
        </span>
        <span className="team-option-name">{t.name}</span>
      </button>)}</div>
    <div className="team-preview franchise-accent" data-franchise={team.code}>
      <div><h2>{team.name}</h2><p>{team.size} on squad · {edition.maxRoster - team.size} places open · {(edition.overseasLimit ?? 0) - team.overseas} overseas places left</p></div>
      <div className="season-actions">
        <button className="primary" disabled={busy} onClick={() => choose(edition.id, team.code)}>Manage {team.code} · {rupees(team.purse)}</button>
        <button className="secondary" disabled={busy} onClick={() => choose(edition.id, team.code, "private")}>Create private room</button>
        <button className="secondary" disabled={busy} onClick={() => choose(edition.id, team.code, "public")}>Create public room</button>
      </div>
    </div>
    <p className="edition">{cricsheet ? <>IPL 2026 match data from <a href="https://cricsheet.org/matches/">Cricsheet</a>
      {" "}(<a href="https://opendatacommons.org/licenses/by/1-0/">ODC Attribution 1.0</a>) · Empty squads · Simulated base prices</> :
      edition.variant === "fresh" ? "Every franchise starts from scratch. All players are available to scout below." :
      "Review the retained squads before starting. Nine bots manage the other franchises."}</p>
    <Shortlist key={edition.id} edition={edition}/>
    <Guide date={edition.asOf} fresh={edition.variant === "fresh"} cricsheet={cricsheet}/>
  </section>
}

function playerMatches(player: Candidate, query: string) {
  const words = player.name.split(/\s+/)
  const initials = words.slice(0, -1).map(word => word[0]).join("") + " " + words.at(-1)
  const fields = [player.name, initials, player.role, player.country, player.setCode, ...(player.priorTeams ?? [])]
  const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "")
  const term = plain(query)
  return !term || fields.some(field => plain(field ?? "").includes(term))
}

function Shortlist({ edition }: { edition: Edition }) {
  const [players, setPlayers] = useState<Candidate[]>([])
  const [query, setQuery] = useState("")
  const [limit, setLimit] = useState(40)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const shown = players.filter(player => playerMatches(player, query))
  async function load() {
    setError("")
    setLoading(true)
    try {
      setPlayers((await api<{players: Candidate[]}>("/api/v1/editions/" + edition.id + "/players")).players)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Shortlist unavailable.")
    } finally {
      setLoading(false)
    }
  }
  return <details className="guide shortlist" onToggle={event => {
    if (event.currentTarget.open && !players.length && !loading) void load()
  }}>
    <summary>{edition.source === "cricsheet-2026" ? "Scout all 202 players" : "Scout the auction shortlist"}</summary>
    {loading && <p role="status">Loading shortlist…</p>}
    {error && <p role="alert">{error} <button className="secondary compact" onClick={() => void load()}>Retry</button></p>}
    {players.length > 0 && <>
      <input type="search" aria-label="Search shortlist" placeholder="Name, role, country or team" value={query} onChange={e => { setQuery(e.target.value); setLimit(40) }}/>
      <p>{shown.length} of {players.length} players</p>
      <div className="shortlist-results">{shown.slice(0, limit).map(p => <details key={p.position} className="member">
        <summary><strong>{p.name}</strong><span>{rupees(p.reserveMinor)}</span></summary>
        <p>{[p.role, p.country, p.setCode ? "Set " + p.setCode : p.category].filter(Boolean).join(" · ")}</p>
        {p.priorTeams?.length ? <p>{edition.source === "cricsheet-2026" ? "2026 match squads" : "2026 squads"} · {p.priorTeams.join(", ")}</p> : null}
        {p.reserveSource && <p>Base price source · {p.reserveSource}</p>}
        <Recent form={p.form}/>
      </details>)}
        {shown.length > limit && <button className="secondary" onClick={() => setLimit(n => n + 40)}>Show more players</button>}
      </div>
    </>}
  </details>
}

export function Recent({ form }: { form?: Form | null }) {
  if (!form) return <p className="edition">T20 form · Nout enough data</p>
  const metrics = [
    ["Runs", form.batting_runs], ["Average", form.batting_average], ["Strike rate", form.batting_strike_rate],
    ["Wickets", form.wickets], ["Economy", form.bowling_economy], ["Fours / sixes", form.fours + " / " + form.sixes],
    ["Catches", form.credited_catches], ["Stumpings", form.credited_stumpings],
  ]
  return <div className="recent">
    <strong>Recent T20 · {form.sample_match_count} covered {form.sample_match_count === 1 ? "match" : "matches"}</strong>
    <p>{form.sample_first_match} – {form.sample_last_match}</p>
    <dl>{metrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? "—"}</dd></div>)}</dl>
  </div>
}

export function Roster({ players, money }: { players: Acquisition[]; money: (value: string) => string }) {
  if (!players.length) return <p className="edition">No players signed yet.</p>
  return <ul className="roster">{players.map(p => <li key={p.position}>
    {p.overseas === undefined ? <><strong>{p.name}</strong><span>{p.role} · {money(p.priceMinor)}</span></> :
      <details className="member"><summary><strong>{p.name}{p.overseas ? " · OS" : ""}</strong>
        <span>{p.role} · {money(p.priceMinor)}</span></summary>
        <p>{p.overseas ? "Overseas" : "Indian"} · {p.retained ? "Pre-auction salary" : "Winning bid"} {money(p.priceMinor)}</p>
        {p.feeMinor && p.feeMinor !== p.priceMinor && <p>Player fee {money(p.feeMinor)}{p.feeExcessMinor &&
          " · BCCI welfare fund " + money(p.feeExcessMinor)}</p>}
        <Recent form={p.form}/>
      </details>}
  </li>)}</ul>
}

export function Nominations({ stage, candidates, submit, busy, multiplayer = false, canStart = true, submitted = 0, saved = false }: {
  stage: "accelerated" | "recall"; candidates: Candidate[]; submit: (p: number[]) => void; busy: boolean
  multiplayer?: boolean; canStart?: boolean; submitted?: number; saved?: boolean
}) {
  const [picked, setPicked] = useState<number[]>([])
  const [query, setQuery] = useState("")
  const shown = candidates.filter(player => playerMatches(player, query))
  return <div className="nominations">
    <p className="eyebrow">Auction paused · Nominations</p>
    <h2>{stage === "accelerated" ? "Accelerated round" : "Final recall"}</h2>
    <p>{stage === "accelerated" ? "Choose players from the rest of the shortlist." : "Bring back unsold players or names yet to be called."}
      {" "}Bots add their own picks. You can continue without selecting anyone.</p>
    {multiplayer && <p className="edition" role="status">{canStart
      ? submitted + (submitted === 1 ? " guest submitted. " : " guests submitted. ") + "Starting includes their saved picks."
      : saved ? "Picks saved. You can revise them before the host starts the round." : "Send your picks before the host starts the round."}</p>}
    <input type="search" aria-label="Search candidates" placeholder="Name, role, country or set" value={query} onChange={e => setQuery(e.target.value)}/>
    <div className="actions">
      <button className="secondary compact" onClick={() => setPicked([...new Set([...picked, ...shown.map(p => p.position)])])}>Select shown</button>
      <button className="secondary compact" onClick={() => setPicked([])}>Clear all</button>
    </div>
    <div className="candidate-list">{shown.map(p => <label key={p.position}>
      <input type="checkbox" checked={picked.includes(p.position)} onChange={e =>
        setPicked(e.target.checked ? [...picked,p.position] : picked.filter(n => n !== p.position))}/>
      <div><strong>{p.name}</strong><p>{[p.setCode, p.role, p.country].filter(Boolean).join(" · ")}</p></div>
      <strong>{rupees(p.reserveMinor)}</strong>
    </label>)}{!shown.length && <p>No matching players.</p>}</div>
    <button className="primary bid" disabled={busy} onClick={() => submit(picked)}>{canStart ? "Continue" : "Save picks"} · {picked.length} selected</button>
  </div>
}

