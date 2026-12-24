import { useSuspenseQuery } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import type { ColumnDef, SortingState } from "@tanstack/react-table"
import { useState } from "react"
import type { SoccerMatchPublic } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { EventDataBadge } from "@/components/Common/EventDataBadge"
import { EventsOnlyFilter } from "@/components/Common/EventsOnlyFilter"
import { SearchInput } from "@/components/Common/SearchInput"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useTablePageSize } from "@/hooks/useTablePageSize"
import { toSortParams } from "@/lib/search"

const SORTABLE_COLUMNS = [
  "match_week",
  "match_date",
  "competition_stage_name",
  "fixture",
  "stadium",
] as const

interface MatchTableProps {
  initialCompetitionSeasonId?: string
}

export function MatchTable({ initialCompetitionSeasonId }: MatchTableProps) {
  const navigate = useNavigate()
  const [competitionFilter, setCompetitionFilter] = useState(
    initialCompetitionSeasonId ?? "all",
  )
  const [teamSearch, setTeamSearch] = useState("")
  const [committedTeamSearch, setCommittedTeamSearch] = useState("")
  const [eventsOnly, setEventsOnly] = useState(false)
  const [page, setPage] = useState(0)
  const [sorting, setSorting] = useState<SortingState>([])
  const [pageSize, setPageSize] = useTablePageSize()

  const commitSearch = () => {
    setCommittedTeamSearch(teamSearch)
    setPage(0)
  }

  const { data } = useSuspenseQuery({
    queryKey: [
      "matches",
      competitionFilter,
      committedTeamSearch,
      eventsOnly,
      sorting,
      page,
      pageSize,
    ],
    queryFn: () =>
      SoccerService.readMatches({
        skip: page * pageSize,
        limit: pageSize,
        competitionSeasonId:
          competitionFilter === "all" ? undefined : competitionFilter,
        teamName: committedTeamSearch || undefined,
        // Sent to the server rather than filtered client-side: this table is
        // paginated server-side, so a client filter would drop rows out of an
        // already-paged slice and leave `data.count` overstating the total.
        hasEvents: eventsOnly || undefined,
        ...toSortParams<(typeof SORTABLE_COLUMNS)[number]>(sorting),
      }),
  })

  // Only show competitions that have ingested matches in the dropdown
  const { data: compsData } = useSuspenseQuery({
    queryKey: ["competitions", "hasMatches"],
    queryFn: () =>
      SoccerService.readCompetitions({ skip: 0, limit: 500, hasMatches: true }),
  })

  const sortedComps = [...(compsData.data ?? [])].sort((a, b) =>
    a.competition_name.localeCompare(b.competition_name),
  )

  const columns: ColumnDef<DataTableFeatures, SoccerMatchPublic>[] = [
    {
      accessorKey: "match_week",
      header: "Wk",
      cell: ({ row }) => (
        <span className="font-mono text-xs text-muted-foreground">
          {row.original.match_week ?? "—"}
        </span>
      ),
    },
    { accessorKey: "match_date", header: "Date" },
    {
      accessorKey: "competition_stage_name",
      header: "Stage",
      cell: ({ row }) => (
        <span className="text-muted-foreground text-xs">
          {row.original.competition_stage_name ?? "—"}
        </span>
      ),
    },
    {
      id: "fixture",
      // The server orders by home team, then away team; an accessor is what
      // makes the column sortable at all.
      accessorFn: (row) => `${row.home_team} ${row.away_team}`,
      header: "Fixture",
      cell: ({ row }) => (
        <span className="flex items-center gap-2">
          {/* A real link, for new tabs and keyboard users. It stops the click
              so the row's own handler doesn't also navigate this tab. */}
          <Link
            to="/match/$matchId"
            params={{ matchId: row.original.id }}
            onClick={(e) => e.stopPropagation()}
            className="font-medium hover:underline"
          >
            {row.original.home_team}{" "}
            <span className="text-muted-foreground font-normal">vs</span>{" "}
            {row.original.away_team}
          </Link>
          <EventDataBadge hasEvents={row.original.has_events ?? false} />
        </span>
      ),
    },
    {
      id: "score",
      header: "Score",
      enableSorting: false,
      cell: ({ row }) => {
        const { home_score, away_score } = row.original
        if (home_score == null || away_score == null) return "—"
        return (
          <span className="font-mono font-medium">
            {home_score} – {away_score}
          </span>
        )
      },
    },
    {
      id: "managers",
      header: "Managers",
      enableSorting: false,
      cell: ({ row }) => {
        const home = row.original.home_manager_name
        const away = row.original.away_manager_name
        if (!home && !away)
          return <span className="text-muted-foreground">—</span>
        return (
          <span className="text-xs text-muted-foreground">
            {home ?? "—"} / {away ?? "—"}
          </span>
        )
      },
    },
    {
      accessorKey: "stadium",
      header: "Stadium",
      cell: ({ row }) => (
        <span className="text-muted-foreground">
          {row.original.stadium ?? "—"}
        </span>
      ),
    },
  ]

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3 items-center">
        <Select
          value={competitionFilter}
          onValueChange={(v) => {
            setCompetitionFilter(v)
            setPage(0)
          }}
        >
          <SelectTrigger className="w-64">
            <SelectValue placeholder="All competitions" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All competitions</SelectItem>
            {sortedComps.map((comp) => (
              <SelectItem key={comp.id} value={comp.id}>
                {/* This dropdown is filtered to hasMatches, not hasEvents, so
                    it holds a mix — the badge is what distinguishes the
                    editions worth filtering to. */}
                <span className="flex items-center gap-2">
                  {comp.competition_name} — {comp.season_name}
                  <EventDataBadge hasEvents={comp.has_events ?? false} />
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <SearchInput
          placeholder="Search team…"
          value={teamSearch}
          committedValue={committedTeamSearch}
          onChange={setTeamSearch}
          onCommit={commitSearch}
        />
        <EventsOnlyFilter
          id="matches-events-only"
          checked={eventsOnly}
          onCheckedChange={(v) => {
            setEventsOnly(v)
            setPage(0)
          }}
        />
        <span className="text-sm text-muted-foreground ml-auto">
          {data.count} matches
        </span>
      </div>
      <DataTable
        columns={columns}
        data={data.data}
        onRowClick={(match) =>
          navigate({ to: "/match/$matchId", params: { matchId: match.id } })
        }
        serverPagination={{
          totalCount: data.count,
          page,
          pageSize,
          onPageChange: setPage,
          sorting: {
            state: sorting,
            onChange: (s) => {
              setSorting(s)
              setPage(0)
            },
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
