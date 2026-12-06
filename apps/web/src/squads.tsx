import { useState } from "react"
import type { Acquisition, AuctionResults, PlayerInfo, Seat } from "./room"
import { Recent, rupees } from "./season"
import "./squads.css"

const groups = [
  ["BAT", "Batters and wicketkeepers"],
  ["BOWL", "Bowlers"],
  ["AR", "All-rounders"],
  ["Unknown", "Unverified role"],
] as const

function groupFor(player: Acquisition) {
  if (player.roleGroup) return player.roleGroup
  switch (player.role.toLowerCase()) {
    case "batter":
    case "wicketkeeper": return "BAT"
    case "bowler": return "BOWL"
    case "all-rounder": return "AR"
    default: return "Unknown"
  }
}

export function PlayerStyle({ player }: { player: PlayerInfo }) {
  const { hand, bowling, bowlingType } = player
  const style = [hand, bowlingType, bowling].filter(Boolean).join(" · ")
  return <p className="player-style">{style || "Playing style unavailable"}</p>
}

export function OverallStats({ player }: { player: PlayerInfo }) {
  const data = player.overall
  if (!data) return <p className="edition">Overall T20 · Nout enough data</p>
  const battingRate = data.ballsFaced ? (100 * data.runs / data.ballsFaced).toFixed(1) : "—"
  const economy = data.ballsBowled ? (6 * data.runsConceded / data.ballsBowled).toFixed(2) : "—"
  return <div className="overall-stats">
    <strong>Overall T20 · {data.matchCount} covered matches</strong>
    <p>{data.firstMatch} – {data.lastMatch}</p>
    <p>{data.runs} runs · {battingRate} strike rate · {data.wickets} wickets · {economy} economy</p>
  </div>
}

export function SquadGroups({ players }: { players: Acquisition[] }) {
  return <div className="squad-groups">{groups.map(([key, description]) => {
    const members = players.filter(player => groupFor(player) === key)
    if (key === "Unknown" && !members.length) return null
    return <section key={key} className="squad-group">
      <h3><strong>{key}</strong><span>{description}</span><span className="group-count">{members.length}</span></h3>
      {!members.length && <p className="edition">No players in this group.</p>}
      <ul>{members.map(player => <li key={player.position}>
        <details className="squad-player">
          <summary>
            <span className="player-main">
              <strong>{player.name}</strong>
              <span className="player-tags">
                {(player.keeper || player.role === "Wicketkeeper") && <span>WK</span>}
                {player.overseas && <span>OS</span>}
              </span>
            </span>
            <span className="player-style">
              {[player.hand, player.bowlingType ?? player.bowling].filter(Boolean).join(" · ") || "Playing style unavailable"}
            </span>
          </summary>
          <div className="squad-player-detail">
            <PlayerStyle player={player}/>
            <p>{player.playingRole ?? (player.retained ? "Retained squad" : player.role)} · {player.retained ? player.role : "Winning bid"} {rupees(player.priceMinor)}</p>
            {player.feeMinor && player.feeMinor !== player.priceMinor && <p>Player fee {rupees(player.feeMinor)}{player.feeExcessMinor &&
              " · BCCI welfare fund " + rupees(player.feeExcessMinor)}</p>}
            <OverallStats player={player}/>
            <Recent form={player.form}/>
            {player.profileSource && <a href={player.profileSource} target="_blank" rel="noreferrer">Player profile source ↗</a>}
          </div>
        </details>
      </li>)}</ul>
    </section>
  })}</div>
}

export function SquadExplorer({ seats, own, overseasLimit, maxRoster, complete }: {
  seats: Seat[]; own: number; overseasLimit?: number; maxRoster: number; complete: boolean
}) {
  const [selected, setSelected] = useState(own)
  const team = seats.find(seat => seat.seat === selected) ?? seats[0]
  if (!team) return null
  const squad = team.squad ?? []
  return <>
    <label htmlFor="squad-team" className="squad-label">View a franchise</label>
    <select id="squad-team" className="squad-select" value={team.seat} onChange={event => setSelected(Number(event.target.value))}>
      {seats.map(seat => <option key={seat.seat} value={seat.seat}>
        {seat.franchise ?? seat.name}{seat.seat === own ? " (your squad)" : ""}
      </option>)}
    </select>
    <div className="squad-metrics franchise-accent" data-franchise={team.name}>
      <strong>{rupees(team.remainingMinor ?? "0")} left</strong>
      <span>{squad.length}/{maxRoster} squad · {squad.filter(p => p.overseas).length}/{overseasLimit} overseas</span>
    </div>
    <p className="edition">WK · Wicketkeeper &nbsp; OS · Overseas</p>
    <SquadGroups players={squad}/>
    {!complete && <a className="back-to-lot" href="#auction-lot">Back to auction ↑</a>}
  </>
}

export function StrengthResults({ results, own }: { results: AuctionResults; own: number }) {
  const winners = results.teams.filter(team => results.winners.includes(team.seat))
  return <div className="strength-results">
    <div className="strength-heading">
      <p className="eyebrow">Auction complete</p>
      <h2>{winners.length ? winners.map(team => team.code).join(" and ") +
        (winners.length > 1 ? " share the win" : " wins") : "No qualifying winner"}</h2>
      {winners.length > 0 && <p>{winners[0].strength.toFixed(1)}% team strength</p>}
    </div>
    <div className="strength-list">{results.teams.map(team => {
      const winner = results.winners.includes(team.seat)
      return <details key={team.seat} className="strength-team franchise-accent" data-franchise={team.code}>
        <summary>
          <span><strong>{team.code}{team.seat === own ? " (you)" : ""}</strong>
            <span className="edition">{winner ? "Winner · " : ""}{!team.eligible ? "Ineligible · " : ""}{team.covered}/{team.xi.length} XI covered</span></span>
          <strong>{team.strength.toFixed(1)}%</strong>
        </summary>
        <div className="strength-breakdown">
          <strong>{team.franchise}</strong>
          <p>Batting {team.batting.toFixed(1)}% · Bowling {team.bowling.toFixed(1)}% · Depth {team.depth.toFixed(1)}%</p>
          <p>{team.squadCovered}/{team.squadSize} squad members have covered T20 records.
            {!team.keeper && " A verified wicketkeeper was unavailable in the selected XI."}</p>
          <ul>{team.xi.map(player => <li key={player.name}>
            <span>{player.name}</span><span>{player.slot}{player.keeper ? " · WK" : ""}{player.overseas ? " · OS" : ""}</span>
          </li>)}</ul>
        </div>
      </details>
    })}</div>
    <details className="guide">
      <summary>How team strength is calculated</summary>
      <p>The model combines batting production and strike rate with bowling wicket rate and economy.
        It blends overall covered T20 performance with up to 50 recent matches, reducing the influence of small or stale samples.</p>
      <p>The strongest XI uses six batting and five bowling assignments, a verified keeper where available, and a maximum of four overseas players.
        Batting and bowling each contribute 45%. The best four reserves contribute 10%.</p>
      <p>Missing data earns no evidence points. Scores are an index from the available data.
        Only squads that meet IPL roster limits and can field a verified keeper qualify.
        Equal displayed strengths share the win.</p>
    </details>
  </div>
}
