import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import { LineupTable } from "@/components/Lineups/LineupTable"
import PendingTable from "@/components/Pending/PendingTable"
import { useMatch } from "@/hooks/useMatch"

export const Route = createFileRoute("/_layout/match/$matchId/")({
  component: MatchOverview,
})

function MatchOverview() {
  const match = useMatch(Route.useParams().matchId)
  const details: [string, string | number | null | undefined][] = [
    ["Date", match.match_date],
    // StatsBomb sends "19:00:00.000".
    ["Kick-off", match.kick_off?.slice(0, 5)],
    ["Competition", `${match.competition_name} — ${match.season_name}`],
    ["Stage", match.competition_stage_name],
    ["Match week", match.match_week],
    ["Stadium", match.stadium],
    ["Referee", match.referee],
    [`${match.home_team} manager`, match.home_manager_name],
    [`${match.away_team} manager`, match.away_manager_name],
  ]

  return (
    <div className="flex flex-col gap-6">
      <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        {details.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {label}
            </dt>
            <dd className="text-sm">{value ?? "—"}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Lineups</h2>
        <Suspense fallback={<PendingTable />}>
          <LineupTable matchId={match.id} />
        </Suspense>
      </div>
    </div>
  )
}
