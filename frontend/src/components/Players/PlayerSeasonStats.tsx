import { useSuspenseQuery } from "@tanstack/react-query"
import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"
import type { PlayerStatsTotals, PlayerStatTotal } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type StatsRow = PlayerStatsTotals & { key: string; label: string }

const mono = (v: string | number) => (
  <span className="font-mono text-xs">{v}</span>
)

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
  {
    accessorKey: "appearances",
    header: "Apps",
    cell: ({ row }) => mono(row.original.appearances),
  },
  {
    accessorKey: "minutes_played",
    header: "Minutes",
    cell: ({ row }) => mono(Math.round(row.original.minutes_played)),
  },
  {
    accessorKey: "xg",
    header: "xG",
    cell: ({ row }) => mono(row.original.xg.toFixed(2)),
  },
  {
    accessorKey: "xg_per_90",
    header: "xG / 90",
    cell: ({ row }) => mono(row.original.xg_per_90.toFixed(2)),
  },
  {
    accessorKey: "xg_per_match",
    header: "xG / match",
    cell: ({ row }) => mono(row.original.xg_per_match.toFixed(2)),
  },
]

const breakdownColumns: ColumnDef<DataTableFeatures, PlayerStatTotal>[] = [
  { accessorKey: "type_name", header: "Event type" },
  {
    accessorKey: "total",
    header: "Total",
    cell: ({ row }) => mono(row.original.total),
  },
  {
    accessorKey: "per_90",
    header: "Per 90",
    cell: ({ row }) => mono(row.original.per_90.toFixed(2)),
  },
  {
    accessorKey: "per_match",
    header: "Per match",
    cell: ({ row }) => mono(row.original.per_match.toFixed(2)),
  },
]

export function PlayerSeasonStats({ playerId }: { playerId: string }) {
  const { data } = useSuspenseQuery({
    queryKey: ["player", playerId, "stats"],
    queryFn: () => SoccerService.readPlayerSeasonStats({ playerId }),
  })
  const [selected, setSelected] = useState("career")

  // The career row is written by the last rollup job, after the season rows.
  if (data.career == null)
    return (
      <p className="text-sm text-muted-foreground">
        Stats for this player haven't been built yet.
      </p>
    )

  const rows: StatsRow[] = [
    ...data.seasons.map((s) => ({
      ...s,
      key: s.competition_season_id,
      label: `${s.competition_name} — ${s.season_name}`,
    })),
    { ...data.career, key: "career", label: "Career" },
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
          <h3 className="font-semibold text-sm">Events by type</h3>
          <Select value={shown.key} onValueChange={setSelected}>
            <SelectTrigger
              className="w-72 h-8 text-sm"
              aria-label="Season for events by type"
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
        {shown.stats.length ? (
          <DataTable
            columns={breakdownColumns}
            data={shown.stats}
            pageSize={shown.stats.length}
          />
        ) : (
          <p className="text-sm text-muted-foreground">No events recorded.</p>
        )}
      </div>
    </div>
  )
}
