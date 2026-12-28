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
import { FilterBar } from "@/components/Common/FilterBar"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { useTablePageSize } from "@/hooks/useTablePageSize"
import { type SortOrder, toSortingState } from "@/lib/search"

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

interface HeaderTooltipProps {
  label: string
  description: string
  focusable?: boolean
}

function HeaderTooltip({
  label,
  description,
  focusable = false,
}: HeaderTooltipProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        {focusable ? (
          <button
            type="button"
            className="cursor-help underline decoration-dotted decoration-muted-foreground/60 underline-offset-4 focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 rounded-sm"
          >
            {label}
          </button>
        ) : (
          <span className="cursor-help underline decoration-dotted decoration-muted-foreground/60 underline-offset-4">
            {label}
          </span>
        )}
      </TooltipTrigger>
      <TooltipContent sideOffset={4}>{description}</TooltipContent>
    </Tooltip>
  )
}

export const eventColumns: ColumnDef<DataTableFeatures, EventPublic>[] = [
  {
    accessorKey: "index",
    header: "#",
    cell: ({ row }) => (
      <span className="tabular-nums text-xs text-muted-foreground">
        {row.original.index}
      </span>
    ),
  },
  {
    accessorKey: "period",
    header: () => <HeaderTooltip label="P" description="Period" />,
    cell: ({ row }) => (
      <span className="tabular-nums">{row.original.period}</span>
    ),
  },
  {
    id: "time",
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
    header: () => (
      <HeaderTooltip label="Poss" description="Possession sequence" />
    ),
    cell: ({ row }) => (
      <span className="tabular-nums text-xs text-muted-foreground">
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
    header: () => (
      <HeaderTooltip label="Dur" description="Duration (seconds)" />
    ),
    cell: ({ row }) => {
      const duration = row.original.duration
      return (
        <span className="tabular-nums text-xs text-muted-foreground">
          {duration != null ? duration.toFixed(2) : "—"}
        </span>
      )
    },
  },
  {
    id: "flags",
    header: () => (
      <HeaderTooltip
        label="Flags"
        description="UP: Under pressure · OC: Off camera · Out: Ball out"
        focusable
      />
    ),
    cell: ({ row }) => {
      const flags = [
        row.original.under_pressure && "UP",
        row.original.off_camera && "OC",
        row.original.out && "Out",
      ].filter((flag): flag is string => Boolean(flag))
      return flags.length ? (
        <span className="inline-flex items-center gap-1">
          {flags.map((flag) => (
            <span
              key={flag}
              className="rounded-sm border border-border bg-muted px-1.5 py-0.5 text-[11px] font-medium leading-none text-muted-foreground"
            >
              {flag}
            </span>
          ))}
        </span>
      ) : null
    },
  },
]

const serverEventColumns = sortableOnly(eventColumns, EVENT_SORT_COLUMNS)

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

  const hasActiveFilters =
    typeFilter !== "all" || teamFilter !== "all" || periodFilter !== "all"

  return (
    <div className="flex flex-col gap-4 min-w-0">
      <FilterBar
        count={`${data.count.toLocaleString()} ${data.count === 1 ? "event" : "events"}`}
      >
        <Select
          value={typeFilter}
          onValueChange={(v) =>
            setFilter({ type: v === "all" ? undefined : v })
          }
        >
          <SelectTrigger size="sm" className="w-44 text-sm">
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
          <SelectTrigger size="sm" className="w-40 text-sm">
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
          <SelectTrigger size="sm" className="w-32 text-sm">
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

        {hasActiveFilters && (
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
      </FilterBar>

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
