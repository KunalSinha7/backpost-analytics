import { useSuspenseQuery } from "@tanstack/react-query"
import { useState } from "react"
import type { TeamStatsTotals } from "@/client"
import { SoccerService } from "@/client"
import { SectionBlock } from "@/components/Common/SectionBlock"
import {
  EventTypesTable,
  type ExtraColumn,
  type Mode,
  StatSections,
  type StatsRow,
} from "@/components/Stats/StatTables"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type Row = TeamStatsTotals & StatsRow

// Per match in "Per match" mode; record columns stay counts.
const perMatch = (
  total: (r: Row) => number,
  perMatchValue: (r: Row) => number,
) => ({
  value: (r: Row, mode: Mode) =>
    mode === "per_match" ? perMatchValue(r).toFixed(2) : total(r).toFixed(0),
})

const overview: ExtraColumn<Row>[] = [
  { header: "P", value: (r) => r.matches_played, totalOnly: true },
  { header: "W", value: (r) => r.wins, totalOnly: true },
  { header: "D", value: (r) => r.draws, totalOnly: true },
  { header: "L", value: (r) => r.losses, totalOnly: true },
  {
    header: "GF",
    ...perMatch(
      (r) => r.goals_for,
      (r) => r.goals_for_per_match,
    ),
  },
  {
    header: "GA",
    ...perMatch(
      (r) => r.goals_against,
      (r) => r.goals_against_per_match,
    ),
  },
]

const RATES = ["per_match"] as const

const hasNoEventData = (season: TeamStatsTotals) =>
  season.matches_played > 0 &&
  season.key_stats.every((stat) => (stat.total ?? 0) === 0)

export function TeamSeasonStats({
  teamId,
  part,
  mode,
  onModeChange,
  hideModeTabs,
}: {
  teamId: string
  part: "stats" | "events"
  mode?: Mode
  onModeChange?: (mode: Mode) => void
  hideModeTabs?: boolean
}) {
  const { data } = useSuspenseQuery({
    queryKey: ["team", teamId, "stats"],
    queryFn: () => SoccerService.readTeamSeasonStats(teamId),
  })
  const [selected, setSelected] = useState("career")

  // The career row is written by the last rollup job, after the season rows.
  if (data.career == null)
    return (
      <p className="text-sm text-muted-foreground">
        Stats for this team haven't been built yet.
      </p>
    )

  const anyNoEventSeason = data.seasons.some(hasNoEventData)

  const rows: Row[] = [
    ...data.seasons.map((s) => ({
      ...s,
      id: s.competition_season_id,
      label: `${s.competition_name} — ${s.season_name}`,
      note: hasNoEventData(s) ? "No event data" : undefined,
    })),
    { ...data.career, id: "career", label: "All time", summary: true },
  ]
  const shown = rows.find((r) => r.id === selected) ?? rows[rows.length - 1]

  if (part === "stats")
    return (
      <div className="flex flex-col gap-4">
        <StatSections
          rows={rows}
          modes={["total", "per_match"]}
          extras={{ Overview: overview }}
          mode={mode}
          onModeChange={onModeChange}
          hideModeTabs={hideModeTabs}
        />
        {anyNoEventSeason && (
          <p className="text-xs text-muted-foreground">
            All time sums all loaded seasons, including matches without event
            data.
          </p>
        )}
      </div>
    )
  return (
    <SectionBlock
      headingLevel="h3"
      title="Events by type"
      right={
        <Select value={shown.id} onValueChange={setSelected}>
          <SelectTrigger
            className="w-72 h-8 text-sm"
            aria-label="Season for events by type"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {rows.map((r) => (
              <SelectItem key={r.id} value={r.id}>
                {r.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      }
    >
      <EventTypesTable stats={shown.stats} countHeader="Total" rates={RATES} />
    </SectionBlock>
  )
}
