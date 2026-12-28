import { useSuspenseQuery } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"
import type { PlayerMatchSummary } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { useTablePageSize } from "@/hooks/useTablePageSize"

interface PlayerMatchTableProps {
  playerId: string
  // Lineups the player is in. The match list reads the stats tables, so it's
  // empty for a while after an ingest even when this isn't 0.
  matchCount: number
}

export function PlayerMatchTable({
  playerId,
  matchCount,
}: PlayerMatchTableProps) {
  const navigate = useNavigate()
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useTablePageSize()

  const { data } = useSuspenseQuery({
    queryKey: ["player", playerId, "matches", page, pageSize],
    queryFn: () =>
      SoccerService.readPlayerMatches({
        playerId,
        skip: page * pageSize,
        limit: pageSize,
      }),
  })

  const columns: ColumnDef<DataTableFeatures, PlayerMatchSummary>[] = [
    { accessorKey: "match_date", header: "Date" },
    {
      id: "competition",
      header: "Competition",
      cell: ({ row }) => (
        <span className="text-xs text-muted-foreground">
          {row.original.competition_name} — {row.original.season_name}
        </span>
      ),
    },
    {
      accessorKey: "team_name",
      header: "Team",
      cell: ({ row }) => (
        <Link
          to="/team/$teamId"
          params={{ teamId: row.original.team_id }}
          onClick={(e) => e.stopPropagation()}
          className="hover:underline"
        >
          {row.original.team_name}
        </Link>
      ),
    },
    {
      id: "opponent",
      header: "Opponent",
      cell: ({ row }) => (
        // A real link, for new tabs and keyboard users. It stops the click so
        // the row's own handler doesn't also navigate this tab.
        <Link
          to="/player/$playerId/match/$matchId"
          params={{ playerId, matchId: row.original.match_id }}
          onClick={(e) => e.stopPropagation()}
          className="font-medium hover:underline"
        >
          <span className="text-muted-foreground font-normal">
            {row.original.is_home ? "vs" : "at"}
          </span>{" "}
          {row.original.opponent_name}
        </Link>
      ),
    },
    {
      id: "score",
      header: "Score",
      cell: ({ row }) => {
        const { team_score, opponent_score } = row.original
        if (team_score == null || opponent_score == null) return "—"
        return (
          <span className="font-medium tabular-nums">
            {team_score} – {opponent_score}
          </span>
        )
      },
    },
    {
      accessorKey: "started",
      header: "Started",
      cell: ({ row }) => (row.original.started ? "Yes" : "No"),
    },
    {
      accessorKey: "minutes_played",
      header: "Minutes",
      cell: ({ row }) => (
        <span className="tabular-nums text-xs">
          {Math.round(row.original.minutes_played)}
        </span>
      ),
    },
    {
      accessorKey: "xg",
      header: "xG",
      cell: ({ row }) => (
        <span className="tabular-nums text-xs">
          {row.original.xg.toFixed(2)}
        </span>
      ),
    },
  ]

  if (data.count === 0)
    return (
      <p className="text-sm text-muted-foreground">
        {matchCount > 0
          ? "Stats for this player's matches haven't been built yet."
          : "This player isn't in any ingested lineup."}
      </p>
    )

  return (
    <DataTable
      columns={columns}
      data={data.data}
      // Server-paged: sorting would only reorder the current page. The API
      // lists newest first.
      enableSorting={false}
      onRowClick={(m) =>
        navigate({
          to: "/player/$playerId/match/$matchId",
          params: { playerId, matchId: m.match_id },
        })
      }
      serverPagination={{
        totalCount: data.count,
        page,
        pageSize,
        onPageChange: setPage,
        onPageSizeChange: (s) => {
          setPageSize(s)
          setPage(0)
        },
      }}
    />
  )
}
