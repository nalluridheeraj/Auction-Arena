import { useState } from "react"
import { api, type Edition } from "./api"
import type { Acquisition, Candidate, Form } from "./room"
import "./season.css"

export function rupees(value: string) {
  const lakh = Number(value)
  return lakh >= 100 ? "₹" + (lakh / 100).toLocaleString("en-IN") + " cr" : "₹" + lakh + " L"
}

export function Guide({ date }: { date?: string }) {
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

export function SeasonHero({ label = "IPL 2027", date, children }: {
  label?: string; date?: string; children?: React.ReactNode
}) {
  return <div className="season-hero">
    <div className="hero-copy">
      <p className="eyebrow">AuctionArena <span> / </span> Solo simulation</p>
      <h1>{label}</h1>
      {date && <p className="snapshot-date"><span aria-hidden="true"/> Pre-auction snapshot · {new Intl.DateTimeFormat("en-IN", {
        day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
      }).format(new Date(date))}</p>}
      {children}
    </div>
  </div>
}

const franchiseColours: Record<string, string> = {
  CSK: "#f7ce42", DC: "#5ca7ff", GT: "#a7bfdc", KKR: "#c0a1ff", LSG: "#65d9cf",
  MI: "#55beff", PBKS: "#ff7985", RR: "#ff90ce", RCB: "#fc7771", SRH: "#ff9a55",
}

export function SeasonPicker({ edition, busy, choose }: {
  edition: Edition; busy: boolean; choose: (id: string, code: string) => void
}) {
  const teams = edition.teams ?? []
  const [code, setCode] = useState(teams[0]?.code)
  const team = teams.find(t => t.code === code)
  if (!team) return null
  return <section className="panel season">
    <SeasonHero label={edition.label} date={edition.asOf}/>
    <dl className="season-totals">
      <div><dt>Franchises</dt><dd>{teams.length}</dd></div>
      <div><dt>Shortlisted</dt><dd>{edition.poolSize}</dd></div>
      <div><dt>Open spots</dt><dd>{teams.reduce((n, t) => n + edition.maxRoster - t.size, 0)}</dd></div>
    </dl>
    <h2>Choose your franchise</h2>
    <div className="franchises">{teams.map(t =>
      <button key={t.code} aria-pressed={code === t.code} onClick={() => setCode(t.code)}>
        <strong className="team-code" style={{ color: franchiseColours[t.code] }}>{t.code}</strong>
        <span>{rupees(t.purse)}</span>
      </button>)}</div>
    <div className="team-preview">
      <div><h2>{team.name}</h2><p>{team.size} on squad · {edition.maxRoster - team.size} places open · {(edition.overseasLimit ?? 0) - team.overseas} overseas places left</p></div>
      <button className="primary" disabled={busy} onClick={() => choose(edition.id, team.code)}>Manage {team.code} · {rupees(team.purse)}</button>
    </div>
    <p className="edition">Review the retained squads before starting. Nine bots manage the other franchises.</p>
    <Shortlist key={edition.id} edition={edition}/>
    <Guide date={edition.asOf}/>
  </section>
}

function Shortlist({ edition }: { edition: Edition }) {
  const [players, setPlayers] = useState<Candidate[]>([])
  const [query, setQuery] = useState("")
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const shown = players.filter(p => [p.name, p.role, p.country, p.setCode].join(" ").toLowerCase().includes(query.trim().toLowerCase()))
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
    <summary>Scout the auction shortlist</summary>
    {loading && <p role="status">Loading shortlist…</p>}
    {error && <p role="alert">{error} <button className="secondary compact" onClick={() => void load()}>Retry</button></p>}
    {players.length > 0 && <>
      <input type="search" aria-label="Search shortlist" placeholder="Name, role, country or set" value={query} onChange={e => setQuery(e.target.value)}/>
      <p>{shown.length} of {players.length} players</p>
      <div className="shortlist-results">{shown.map(p => <details key={p.position} className="member">
        <summary><strong>{p.name}</strong><span>{rupees(p.reserveMinor)}</span></summary>
        <p>{p.role} · {p.country} · Set {p.setCode}</p>
        <Recent form={p.form}/>
      </details>)}</div>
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

export function Nominations({ stage, candidates, submit, busy }: {
  stage: "accelerated" | "recall"; candidates: Candidate[]; submit: (p: number[]) => void; busy: boolean
}) {
  const [picked, setPicked] = useState<number[]>([])
  const [query, setQuery] = useState("")
  const shown = candidates.filter(p => [p.name, p.role, p.country, p.setCode].join(" ").toLowerCase().includes(query.trim().toLowerCase()))
  return <div className="nominations">
    <p className="eyebrow">Auction paused · Nominations</p>
    <h2>{stage === "accelerated" ? "Accelerated round" : "Final recall"}</h2>
    <p>{stage === "accelerated" ? "Choose players from the rest of the shortlist." : "Bring back unsold players or names yet to be called."}
      {" "}Bots add their own picks. You can continue without selecting anyone.</p>
    <input type="search" aria-label="Search candidates" placeholder="Name, role, country or set" value={query} onChange={e => setQuery(e.target.value)}/>
    <div className="actions">
      <button className="secondary compact" onClick={() => setPicked([...new Set([...picked, ...shown.map(p => p.position)])])}>Select shown</button>
      <button className="secondary compact" onClick={() => setPicked([])}>Clear all</button>
    </div>
    <div className="candidate-list">{shown.map(p => <label key={p.position}>
      <input type="checkbox" checked={picked.includes(p.position)} onChange={e =>
        setPicked(e.target.checked ? [...picked,p.position] : picked.filter(n => n !== p.position))}/>
      <div><strong>{p.name}</strong><p>{p.setCode} · {p.role} · {p.country}</p></div>
      <strong>{rupees(p.reserveMinor)}</strong>
    </label>)}{!shown.length && <p>No matching players.</p>}</div>
    <button className="primary bid" disabled={busy} onClick={() => submit(picked)}>Continue · {picked.length} selected</button>
  </div>
}
