import { useSuspenseQuery } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"
import type { EventPublic } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
  sortableOnly,
} from "@/components/Common/DataTable"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useTablePageSize } from "@/hooks/useTablePageSize"
import { type SortOrder, toSortingState } from "@/lib/search"

// The columns the events endpoint can order by.
export const EVENT_SORT_COLUMNS = [
  "index",
  "period",
  "time",
  "possession",
  "play_pattern_name",
  "type_name",
  "duration",
] as const

function formatLocation(
  x: number | null | undefined,
  y: number | null | undefined,
): string {
  if (x == null || y == null) return "—"
  return `${x.toFixed(1)}, ${y.toFixed(1)}`
}

export const eventColumns: ColumnDef<DataTableFeatures, EventPublic>[] = [
  {
    accessorKey: "index",
    header: "#",
    cell: ({ row }) => (
      <span className="font-mono text-xs text-muted-foreground">
        {row.original.index}
      </span>
    ),
  },
  {
    accessorKey: "period",
    header: "P",
    cell: ({ row }) => row.original.period,
  },
  {
    id: "time",
    // The server orders by the event's index, which is match order; an
    // accessor is what makes the column sortable at all.
    accessorFn: (row) => row.index,
    header: "Time",
    cell: ({ row }) => (
      <span className="font-mono text-xs">
        {row.original.timestamp ??
          `${String(row.original.minute).padStart(2, "0")}:${String(row.original.second).padStart(2, "0")}`}
      </span>
    ),
  },
  {
    accessorKey: "possession",
    header: "Poss",
    cell: ({ row }) => (
      <span className="font-mono text-xs text-muted-foreground">
        {row.original.possession ?? "—"}
      </span>
    ),
  },
  {
    accessorKey: "play_pattern_name",
    header: "Pattern",
    cell: ({ row }) => (
      <span className="text-xs text-muted-foreground">
        {row.original.play_pattern_name ?? "—"}
      </span>
    ),
  },
  { accessorKey: "type_name", header: "Type" },
  { accessorKey: "team", header: "Team" },
  {
    accessorKey: "player",
    header: "Player",
    cell: ({ row }) => {
      const { player, player_id, match_id } = row.original
      if (!player || !player_id) return player ?? "—"
      // The player's page for this match. Stops the click so the row's own
      // handler (the visualizer) doesn't also navigate.
      return (
        <Link
          to="/player/$playerId/match/$matchId"
          params={{ playerId: player_id, matchId: match_id }}
          onClick={(e) => e.stopPropagation()}
          className="hover:underline"
        >
          {player}
        </Link>
      )
    },
  },
  {
    id: "location",
    header: "Location",
    cell: ({ row }) => (
      <span className="font-mono text-xs">
        {formatLocation(row.original.location_x, row.original.location_y)}
      </span>
    ),
  },
  {
    accessorKey: "duration",
    header: "Dur",
    cell: ({ row }) => {
      const d = row.original.duration
      return (
        <span className="font-mono text-xs text-muted-foreground">
          {d != null ? d.toFixed(2) : "—"}
        </span>
      )
    },
  },
  {
    id: "flags",
    header: "Flags",
    cell: ({ row }) => {
      const flags = [
        row.original.under_pressure && "UP",
        row.original.off_camera && "OC",
        row.original.out && "Out",
      ].filter(Boolean)
      return flags.length ? (
        <span className="text-xs text-amber-600">{flags.join(" ")}</span>
      ) : null
    },
  },
]

const serverEventColumns = sortableOnly(eventColumns, EVENT_SORT_COLUMNS)

// Where a click on an event row goes: its possession on the Visualize tab.
export const visualizeEvent = (matchId: string, event: EventPublic) => ({
  to: "/match/$matchId/visualize" as const,
  params: { matchId },
  search:
    event.possession != null
      ? { sequence: "possession" as const, possession: event.possession }
      : {},
})

export interface EventTableFilters {
  type?: string
  team?: string
  period?: number
  sort?: (typeof EVENT_SORT_COLUMNS)[number]
  order?: SortOrder
}

interface EventTableProps {
  matchId: string
  filters: EventTableFilters
  onFiltersChange: (filters: EventTableFilters) => void
}

export function EventTable({
  matchId,
  filters,
  onFiltersChange,
}: EventTableProps) {
  const navigate = useNavigate()
  const typeFilter = filters.type ?? "all"
  const teamFilter = filters.team ?? "all"
  const periodFilter = filters.period != null ? String(filters.period) : "all"
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useTablePageSize()

  const setFilter = (next: EventTableFilters) => {
    onFiltersChange({ ...filters, ...next })
    setPage(0)
  }

  const { data } = useSuspenseQuery({
    queryKey: [
      "events",
      matchId,
      typeFilter,
      teamFilter,
      periodFilter,
      filters.sort,
      filters.order,
      page,
      pageSize,
    ],
    queryFn: () =>
      SoccerService.readEvents({
        matchId,
        skip: page * pageSize,
        limit: pageSize,
        typeName: filters.type,
        team: filters.team,
        period: filters.period,
        sort: filters.sort,
        order: filters.order,
      }),
  })

  const { data: allEvents } = useSuspenseQuery({
    queryKey: ["events", matchId, "all"],
    queryFn: () => SoccerService.readEvents({ matchId, skip: 0, limit: 10000 }),
  })

  const types = [...new Set(allEvents.data.map((e) => e.type_name))].sort()
  const teams = [...new Set(allEvents.data.map((e) => e.team))].sort()
  const periods = [
    ...new Set(allEvents.data.map((e) => String(e.period))),
  ].sort()

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-3 items-center">
        <Select
          value={typeFilter}
          onValueChange={(v) =>
            setFilter({ type: v === "all" ? undefined : v })
          }
        >
          <SelectTrigger className="w-44 h-8 text-sm">
            <SelectValue placeholder="Event type" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All types</SelectItem>
            {types.map((t) => (
              <SelectItem key={t} value={t}>
                {t}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={teamFilter}
          onValueChange={(v) =>
            setFilter({ team: v === "all" ? undefined : v })
          }
        >
          <SelectTrigger className="w-40 h-8 text-sm">
            <SelectValue placeholder="Team" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Both teams</SelectItem>
            {teams.map((t) => (
              <SelectItem key={t} value={t}>
                {t}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={periodFilter}
          onValueChange={(v) =>
            setFilter({ period: v === "all" ? undefined : Number(v) })
          }
        >
          <SelectTrigger className="w-32 h-8 text-sm">
            <SelectValue placeholder="Period" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All periods</SelectItem>
            {periods.map((p) => (
              <SelectItem key={p} value={p}>
                Period {p}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {(typeFilter !== "all" ||
          teamFilter !== "all" ||
          periodFilter !== "all") && (
          <button
            type="button"
            onClick={() => {
              onFiltersChange({ sort: filters.sort, order: filters.order })
              setPage(0)
            }}
            className="text-xs text-muted-foreground hover:text-foreground underline"
          >
            Clear filters
          </button>
        )}
      </div>

      <DataTable
        columns={serverEventColumns}
        data={data.data}
        onRowClick={(event) => navigate(visualizeEvent(matchId, event))}
        serverPagination={{
          totalCount: data.count,
          page,
          pageSize,
          onPageChange: setPage,
          sorting: {
            state: toSortingState(filters.sort, filters.order),
            onChange: ([next]) =>
              setFilter({
                sort: next?.id as EventTableFilters["sort"],
                order: next ? (next.desc ? "desc" : "asc") : undefined,
              }),
          },
          onPageSizeChange: (s) => {
            setPageSize(s)
            setPage(0)
          },
        }}
      />
    </div>
  )
}
