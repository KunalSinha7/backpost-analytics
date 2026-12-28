import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Suspense, useState } from "react"

import { SoccerService, type TeamStatsTotals } from "@/client"
import {
  MetricStrip,
  type MetricStripItem,
} from "@/components/Common/MetricStrip"
import PendingTable from "@/components/Pending/PendingTable"
import { MODE_LABELS, type Mode } from "@/components/Stats/StatTables"
import { TeamMatchTable } from "@/components/Teams/TeamMatchTable"
import { TeamSeasonStats } from "@/components/Teams/TeamSeasonStats"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

export const Route = createFileRoute("/_layout/team/$teamId/")({
  component: TeamOverview,
})

const TEAM_MODES = ["total", "per_match"] as const

function teamHeadlineMetrics(career: TeamStatsTotals): MetricStripItem[] {
  const hasEventData =
    career.xg_for > 0 || career.key_stats.some((stat) => (stat.total ?? 0) > 0)

  return [
    {
      label: "Record",
      value: `${career.wins}–${career.draws}–${career.losses}`,
      accent: true,
    },
    {
      label: "GF–GA",
      value: `${career.goals_for}–${career.goals_against}`,
    },
    { label: "Matches", value: career.matches_played },
    ...(hasEventData ? [{ label: "xG", value: career.xg_for.toFixed(2) }] : []),
  ]
}

function TeamOverview() {
  const { teamId } = Route.useParams()
  const [activeTab, setActiveTab] = useState("stats")
  const [mode, setMode] = useState<Mode>("total")

  const { data: seasonStats } = useQuery({
    queryKey: ["team", teamId, "stats"],
    queryFn: () => SoccerService.readTeamSeasonStats(teamId),
  })

  const headlineMetrics = seasonStats?.career
    ? teamHeadlineMetrics(seasonStats.career)
    : []

  return (
    <div className="flex flex-col gap-5">
      {headlineMetrics.length > 0 && (
        <div className="flex flex-wrap items-end justify-end">
          <MetricStrip items={headlineMetrics} />
        </div>
      )}
      <Tabs value={activeTab} onValueChange={setActiveTab} className="gap-5">
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border">
          <TabsList variant="underline" className="border-b-0">
            <TabsTrigger value="stats">Stats</TabsTrigger>
            <TabsTrigger value="matches">Matches</TabsTrigger>
            <TabsTrigger value="events">Events by type</TabsTrigger>
          </TabsList>
          {activeTab === "stats" && seasonStats?.career != null && (
            <div className="pb-1.5">
              <Tabs
                variant="segmented"
                value={mode}
                onValueChange={(value) => setMode(value as Mode)}
              >
                <TabsList aria-label="Show stats as">
                  {TEAM_MODES.map((m) => (
                    <TabsTrigger key={m} value={m}>
                      {MODE_LABELS[m]}
                    </TabsTrigger>
                  ))}
                </TabsList>
              </Tabs>
            </div>
          )}
        </div>
        <TabsContent value="stats">
          <Suspense fallback={<PendingTable />}>
            <TeamSeasonStats
              teamId={teamId}
              part="stats"
              mode={mode}
              onModeChange={setMode}
              hideModeTabs
            />
          </Suspense>
        </TabsContent>
        <TabsContent value="matches">
          <Suspense fallback={<PendingTable />}>
            <TeamMatchTable teamId={teamId} />
          </Suspense>
        </TabsContent>
        <TabsContent value="events">
          <Suspense fallback={<PendingTable />}>
            <TeamSeasonStats teamId={teamId} part="events" />
          </Suspense>
        </TabsContent>
      </Tabs>
    </div>
  )
}
