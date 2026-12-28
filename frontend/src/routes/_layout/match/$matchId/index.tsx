import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import {
  MetricStrip,
  type MetricStripItem,
} from "@/components/Common/MetricStrip"
import { SectionBlock } from "@/components/Common/SectionBlock"
import { LineupTable } from "@/components/Lineups/LineupTable"
import PendingTable from "@/components/Pending/PendingTable"
import { useMatch } from "@/hooks/useMatch"

export const Route = createFileRoute("/_layout/match/$matchId/")({
  component: MatchOverview,
})

function MatchOverview() {
  const match = useMatch(Route.useParams().matchId)
  const items: MetricStripItem[] = [
    { label: "Kick-off", value: match.kick_off?.slice(0, 5) ?? "—" },
    ...(match.competition_stage_name
      ? [{ label: "Stage", value: match.competition_stage_name }]
      : []),
    { label: "Stadium", value: match.stadium ?? "—" },
    { label: "Referee", value: match.referee ?? "—" },
    {
      label: `${match.home_team} manager`,
      value: match.home_manager_name ?? "—",
    },
    {
      label: `${match.away_team} manager`,
      value: match.away_manager_name ?? "—",
    },
  ]

  return (
    <div className="flex flex-col gap-8">
      <MetricStrip
        items={items}
        className="gap-x-8 gap-y-4 pb-5 border-b border-border [&_dd]:text-sm [&_dd]:font-medium"
      />
      <SectionBlock title="Lineups" headingLevel="h2">
        <Suspense fallback={<PendingTable />}>
          <LineupTable
            matchId={match.id}
            homeTeamName={match.home_team}
            awayTeamName={match.away_team}
          />
        </Suspense>
      </SectionBlock>
    </div>
  )
}
