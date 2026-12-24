import type { ColumnDef } from "@tanstack/react-table"

import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"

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
}

type Rate = "per_90" | "per_match"

interface Row {
  label: string
  // A qualifier value under its event type.
  detail: boolean
  n: number
  pct?: number | null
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
  withPct: boolean,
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
    ...(withPct
      ? [
          {
            id: "pct",
            header: "%",
            cell: ({ row }) =>
              mono(
                row.original.pct == null ? "—" : row.original.pct.toFixed(1),
              ),
          } satisfies ColumnDef<DataTableFeatures, Row>,
        ]
      : []),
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

export function KeyStatsTable({
  stats,
  countHeader,
  rates,
}: TableProps & { stats: KeyStatLine[] }) {
  const rows: Row[] = stats.map((s) => ({
    label: s.name,
    detail: false,
    n: s.total ?? s.count ?? 0,
    pct: s.pct,
    per_90: s.per_90,
    per_match: s.per_match,
  }))
  return (
    <DataTable
      columns={columns("Stat", countHeader, rates, true)}
      data={rows}
      pageSize={rows.length}
      enableSorting={false}
    />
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
      columns={columns("Event type", countHeader, rates, false)}
      data={rows}
      pageSize={rows.length}
      enableSorting={false}
    />
  )
}
