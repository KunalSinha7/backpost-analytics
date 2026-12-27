import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"

import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"

// The API's event-count lines (player or team, season or match) and key
// stats, reduced to what the tables show.
interface CountLine {
  type_name: string
  qualifier: string
  value: string
  total?: number
  count?: number
  per_90?: number
  per_match?: number
  breakdown: CountLine[]
}

interface KeyStatLine {
  name: string
  total?: number
  count?: number
  per_90?: number
  per_match?: number
  pct: number | null
  decimal: boolean
}

type Rate = "per_90" | "per_match"

interface Row {
  label: string
  // A qualifier value under its event type.
  detail: boolean
  n: number
  per_90?: number
  per_match?: number
}

const RATE_HEADERS: Record<Rate, string> = {
  per_90: "Per 90",
  per_match: "Per match",
}

const mono = (v: string | number) => (
  <span className="font-mono text-xs">{v}</span>
)

// pass_outcome → "Pass outcome"
const humanize = (column: string) =>
  column.charAt(0).toUpperCase() + column.slice(1).replace(/_/g, " ")

const qualifierLabel = ({ qualifier, value }: CountLine) =>
  value === "true" ? humanize(qualifier) : `${humanize(qualifier)}: ${value}`

// Each type, followed by its qualifier values. The API orders both.
function eventRows(stats: CountLine[]): Row[] {
  return stats.flatMap((line) => [
    {
      label: line.type_name,
      detail: false,
      n: line.total ?? line.count ?? 0,
      per_90: line.per_90,
      per_match: line.per_match,
    },
    ...line.breakdown.map((b) => ({
      label: qualifierLabel(b),
      detail: true,
      n: b.total ?? b.count ?? 0,
      per_90: b.per_90,
      per_match: b.per_match,
    })),
  ])
}

function columns(
  nameHeader: string,
  countHeader: string,
  rates: readonly Rate[],
): ColumnDef<DataTableFeatures, Row>[] {
  return [
    {
      accessorKey: "label",
      header: nameHeader,
      cell: ({ row }) =>
        row.original.detail ? (
          <span className="pl-6 text-muted-foreground">
            {row.original.label}
          </span>
        ) : (
          row.original.label
        ),
    },
    {
      accessorKey: "n",
      header: countHeader,
      cell: ({ row }) => mono(row.original.n),
    },
    ...rates.map(
      (rate): ColumnDef<DataTableFeatures, Row> => ({
        id: rate,
        header: RATE_HEADERS[rate],
        cell: ({ row }) => mono((row.original[rate] ?? 0).toFixed(2)),
      }),
    ),
  ]
}

interface TableProps {
  // "Total" for a season or a career, "Count" for one match.
  countHeader: string
  rates: readonly Rate[]
}

export type Mode = "total" | "per_90" | "per_match"

const MODE_LABELS: Record<Mode, string> = {
  total: "Totals",
  per_90: "Per 90",
  per_match: "Per match",
}

// One row of the section tables: a competition season, the career, or a
// single match.
export interface StatsRow {
  id: string
  label: string
  // The career (or all-time) row, shown last and in bold.
  summary?: boolean
  // Ordered by section, then by position in it (the stat_group tables).
  key_stats: (KeyStatLine & { group: string; rated: boolean })[]
}

// A column that isn't a key stat, such as minutes or xG.
export interface ExtraColumn<R> {
  header: string
  value: (row: R, mode: Mode) => string | number
  // A count with no rate, such as minutes: shown under Totals only.
  totalOnly?: boolean
}

const keyStatValue = (stat: KeyStatLine, mode: Mode) => {
  if (mode === "total") {
    // Counts are whole; decimals such as xG show 2 places, even when 0.
    const total = stat.total ?? stat.count ?? 0
    return stat.decimal ? total.toFixed(2) : total
  }
  return (stat[mode] ?? 0).toFixed(2)
}

function sectionColumns<R extends StatsRow>(
  rows: R[],
  group: string,
  mode: Mode,
  extra: ExtraColumn<R>[],
): ColumnDef<DataTableFeatures, R>[] {
  const stats = rows[0].key_stats.filter((s) => s.group === group)
  const label: ColumnDef<DataTableFeatures, R> = {
    id: "label",
    header: rows.length > 1 ? "Season" : "Match",
    cell: ({ row }) =>
      row.original.summary ? (
        <span className="font-semibold">{row.original.label}</span>
      ) : (
        row.original.label
      ),
  }
  const find = (row: R, name: string) =>
    row.key_stats.find((s) => s.name === name)
  return [
    label,
    ...extra
      .filter((c) => mode === "total" || !c.totalOnly)
      .map(
        (c, i): ColumnDef<DataTableFeatures, R> => ({
          id: `extra-${i}`,
          header: c.header,
          cell: ({ row }) => mono(c.value(row.original, mode)),
        }),
      ),
    ...stats.flatMap((stat): ColumnDef<DataTableFeatures, R>[] => {
      const value: ColumnDef<DataTableFeatures, R> = {
        id: stat.name,
        header: stat.name,
        cell: ({ row }) => {
          const s = find(row.original, stat.name)
          return mono(s ? keyStatValue(s, mode) : "—")
        },
      }
      // A percentage of a related stat (passes completed of passes): the
      // same in every mode, and "—" where that stat is 0.
      if (!stat.rated) return [value]
      return [
        value,
        {
          id: `${stat.name} %`,
          header: `${stat.name} %`,
          cell: ({ row }) => {
            const pct = find(row.original, stat.name)?.pct
            return mono(pct == null ? "—" : pct.toFixed(1))
          },
        },
      ]
    }),
  ]
}

// A table per section (goalkeeping, overview, attacking, midfield, defense),
// in the API's order: a row per season (or one for a match), a column per stat.
export function StatSections<R extends StatsRow>({
  rows,
  modes,
  extras = {},
}: {
  rows: R[]
  // The first is the default; a lone mode shows no switch.
  modes: Mode[]
  // Columns before a section's key stats, by section name, such as minutes
  // in Overview.
  extras?: Partial<Record<string, ExtraColumn<R>[]>>
}) {
  const [mode, setMode] = useState<Mode>(modes[0])
  // The sections, in the order the API lists their stats.
  const sections = [...new Set(rows[0].key_stats.map((s) => s.group))]
  return (
    <div className="flex flex-col gap-4">
      {modes.length > 1 && (
        <Tabs value={mode} onValueChange={(v) => setMode(v as Mode)}>
          <TabsList aria-label="Show stats as">
            {modes.map((m) => (
              <TabsTrigger key={m} value={m}>
                {MODE_LABELS[m]}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      )}
      {sections.map((group) => (
        <section key={group} className="flex flex-col gap-2">
          <h3 className="font-semibold text-sm">{group}</h3>
          <DataTable
            columns={sectionColumns(rows, group, mode, extras[group] ?? [])}
            data={rows}
            pageSize={rows.length}
            enableSorting={false}
          />
        </section>
      ))}
    </div>
  )
}

// Sorting is off: it would pull qualifier rows away from their type.
export function EventTypesTable({
  stats,
  countHeader,
  rates,
}: TableProps & { stats: CountLine[] }) {
  if (!stats.length)
    return <p className="text-sm text-muted-foreground">No events recorded.</p>
  const rows = eventRows(stats)
  return (
    <DataTable
      columns={columns("Event type", countHeader, rates)}
      data={rows}
      pageSize={rows.length}
      enableSorting={false}
    />
  )
}
