import { useSuspenseQuery } from "@tanstack/react-query"
import { useState } from "react"
import type { TeamStatsTotals } from "@/client"
import { SoccerService } from "@/client"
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
  digits = 0,
) => ({
  value: (r: Row, mode: Mode) =>
    mode === "per_match"
      ? perMatchValue(r).toFixed(2)
      : total(r).toFixed(digits),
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
  {
    header: "xG",
    ...perMatch(
      (r) => r.xg_for,
      (r) => r.xg_for_per_match,
      2,
    ),
  },
  {
    header: "xGA",
    ...perMatch(
      (r) => r.xg_against,
      (r) => r.xg_against_per_match,
      2,
    ),
  },
]

const RATES = ["per_match"] as const

// One part of the page, which shows each under its own tab: the season
// tables, or the events by type of one season.
export function TeamSeasonStats({
  teamId,
  part,
}: {
  teamId: string
  part: "stats" | "events"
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

  const rows: Row[] = [
    ...data.seasons.map((s) => ({
      ...s,
      id: s.competition_season_id,
      label: `${s.competition_name} — ${s.season_name}`,
    })),
    { ...data.career, id: "career", label: "All time", summary: true },
  ]
  const shown = rows.find((r) => r.id === selected) ?? rows[rows.length - 1]

  if (part === "stats")
    return (
      <StatSections
        rows={rows}
        modes={["total", "per_match"]}
        overview={overview}
      />
    )
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-semibold text-sm">Events by type</h3>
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
      </div>
      <EventTypesTable stats={shown.stats} countHeader="Total" rates={RATES} />
    </div>
  )
}
