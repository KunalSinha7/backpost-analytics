import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Suspense, useState } from "react"

import { type PlayerStatsTotals, SoccerService } from "@/client"
import {
  MetricStrip,
  type MetricStripItem,
} from "@/components/Common/MetricStrip"
import PendingTable from "@/components/Pending/PendingTable"
import { PlayerMatchTable } from "@/components/Players/PlayerMatchTable"
import { PlayerSeasonStats } from "@/components/Players/PlayerSeasonStats"
import { MODE_LABELS, type Mode } from "@/components/Stats/StatTables"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { usePlayer } from "@/hooks/usePlayer"

export const Route = createFileRoute("/_layout/player/$playerId/")({
  component: PlayerOverview,
})

const PLAYER_MODES = ["total", "per_90", "per_match"] as const

function playerHeadlineMetrics(career: PlayerStatsTotals): MetricStripItem[] {
  const findStat = (name: string) =>
    career.key_stats.find((stat) => stat.name === name)

  if (career.minutes_in_goal > 0) {
    const cleanSheets = findStat("Clean sheets")
    const saves = findStat("Saves")
    return [
      {
        label: "Minutes in goal",
        value: Math.round(career.minutes_in_goal),
        accent: true,
      },
      ...(cleanSheets
        ? [{ label: "Clean sheets", value: cleanSheets.total ?? 0 }]
        : []),
      {
        label: "Saves %",
        value: saves?.pct != null ? `${saves.pct.toFixed(1)}%` : "—",
      },
    ]
  }

  const goals = findStat("Goals")
  const assists = findStat("Assists")
  return [
    { label: "Goals", value: goals?.total ?? 0, accent: true },
    { label: "xG", value: career.xg.toFixed(2) },
    { label: "Assists", value: assists?.total ?? 0 },
    { label: "Apps", value: career.appearances },
  ]
}

function PlayerOverview() {
  const { playerId } = Route.useParams()
  const player = usePlayer(playerId)
  const [activeTab, setActiveTab] = useState("stats")
  const [mode, setMode] = useState<Mode>("total")

  const { data: seasonStats } = useQuery({
    queryKey: ["player", playerId, "stats"],
    queryFn: () => SoccerService.readPlayerSeasonStats({ playerId }),
  })

  const headlineMetrics = seasonStats?.career
    ? playerHeadlineMetrics(seasonStats.career)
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
                  {PLAYER_MODES.map((m) => (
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
            <PlayerSeasonStats
              playerId={playerId}
              part="stats"
              mode={mode}
              onModeChange={setMode}
              hideModeTabs
            />
          </Suspense>
        </TabsContent>
        <TabsContent value="matches">
          <Suspense fallback={<PendingTable />}>
            <PlayerMatchTable
              playerId={playerId}
              matchCount={player.match_count ?? 0}
            />
          </Suspense>
        </TabsContent>
        <TabsContent value="events">
          <Suspense fallback={<PendingTable />}>
            <PlayerSeasonStats playerId={playerId} part="events" />
          </Suspense>
        </TabsContent>
      </Tabs>
    </div>
  )
}
