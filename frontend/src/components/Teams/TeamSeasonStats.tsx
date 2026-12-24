import { useSuspenseQuery } from "@tanstack/react-query"
import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"
import type { TeamStatsTotals } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { EventTypesTable, KeyStatsTable } from "@/components/Stats/StatTables"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type StatsRow = TeamStatsTotals & { key: string; label: string }

const mono = (v: string | number) => (
  <span className="font-mono text-xs">{v}</span>
)

const number = (
  key: keyof TeamStatsTotals & string,
  header: string,
  digits?: number,
): ColumnDef<DataTableFeatures, StatsRow> => ({
  accessorKey: key,
  header,
  cell: ({ row }) => {
    const v = row.original[key] as number
    return mono(digits == null ? v : v.toFixed(digits))
  },
})

const summaryColumns: ColumnDef<DataTableFeatures, StatsRow>[] = [
  {
    accessorKey: "label",
    header: "Season",
    cell: ({ row }) =>
      row.original.key === "career" ? (
        <span className="font-semibold">{row.original.label}</span>
      ) : (
        row.original.label
      ),
  },
  number("matches_played", "P"),
  number("wins", "W"),
  number("draws", "D"),
  number("losses", "L"),
  number("goals_for", "GF"),
  number("goals_against", "GA"),
  number("xg_for", "xG", 2),
  number("xg_against", "xGA", 2),
  number("xg_for_per_match", "xG / match", 2),
]

const RATES = ["per_match"] as const

export function TeamSeasonStats({ teamId }: { teamId: string }) {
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

  const rows: StatsRow[] = [
    ...data.seasons.map((s) => ({
      ...s,
      key: s.competition_season_id,
      label: `${s.competition_name} — ${s.season_name}`,
    })),
    { ...data.career, key: "career", label: "All time" },
  ]
  const shown = rows.find((r) => r.key === selected) ?? rows[rows.length - 1]

  return (
    <div className="flex flex-col gap-4">
      <DataTable
        columns={summaryColumns}
        data={rows}
        pageSize={rows.length}
        enableSorting={false}
      />
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="font-semibold text-sm">Key stats and events</h3>
          <Select value={shown.key} onValueChange={setSelected}>
            <SelectTrigger
              className="w-72 h-8 text-sm"
              aria-label="Season for key stats and events"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {rows.map((r) => (
                <SelectItem key={r.key} value={r.key}>
                  {r.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <KeyStatsTable
          stats={shown.key_stats}
          countHeader="Total"
          rates={RATES}
        />
        <EventTypesTable
          stats={shown.stats}
          countHeader="Total"
          rates={RATES}
        />
      </div>
    </div>
  )
}
