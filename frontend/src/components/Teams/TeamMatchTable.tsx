import { useSuspenseQuery } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"
import type { TeamMatchSummary } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { useTablePageSize } from "@/hooks/useTablePageSize"

const numeric = (v: string | number) => (
  <span className="tabular-nums text-xs">{v}</span>
)

export function TeamMatchTable({ teamId }: { teamId: string }) {
  const navigate = useNavigate()
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useTablePageSize()

  const { data } = useSuspenseQuery({
    queryKey: ["team", teamId, "matches", page, pageSize],
    queryFn: () =>
      SoccerService.readTeamMatches({
        teamId,
        skip: page * pageSize,
        limit: pageSize,
      }),
  })

  const columns: ColumnDef<DataTableFeatures, TeamMatchSummary>[] = [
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
      id: "opponent",
      header: "Opponent",
      cell: ({ row }) => (
        // A real link, for new tabs and keyboard users. It stops the click so
        // the row's own handler doesn't also navigate this tab.
        <Link
          to="/team/$teamId/match/$matchId"
          params={{ teamId, matchId: row.original.match_id }}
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
        const { goals_for, goals_against } = row.original
        if (goals_for == null || goals_against == null) return "—"
        return (
          <span className="font-medium tabular-nums">
            {goals_for} – {goals_against}
          </span>
        )
      },
    },
    {
      accessorKey: "result",
      header: "Result",
      cell: ({ row }) => row.original.result ?? "—",
    },
    {
      accessorKey: "xg_for",
      header: "xG",
      cell: ({ row }) => numeric(row.original.xg_for.toFixed(2)),
    },
    {
      accessorKey: "xg_against",
      header: "xGA",
      cell: ({ row }) => numeric(row.original.xg_against.toFixed(2)),
    },
  ]

  if (data.count === 0)
    return (
      <p className="text-sm text-muted-foreground">
        Stats for this team's matches haven't been built yet.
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
          to: "/team/$teamId/match/$matchId",
          params: { teamId, matchId: m.match_id },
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
