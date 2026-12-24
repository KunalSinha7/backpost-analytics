import { useSuspenseQuery } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import type { ColumnDef, SortingState } from "@tanstack/react-table"
import { useState } from "react"
import type { PlayerPublic } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
  sortableOnly,
} from "@/components/Common/DataTable"
import { SearchInput } from "@/components/Common/SearchInput"
import { useTablePageSize } from "@/hooks/useTablePageSize"
import { toSortParams } from "@/lib/search"

const SORTABLE_COLUMNS = [
  "name",
  "nationality",
  "statsbomb_id",
  "match_count",
] as const

export function PlayerTable() {
  const navigate = useNavigate()
  const [search, setSearch] = useState("")
  const [committedSearch, setCommittedSearch] = useState("")
  const [page, setPage] = useState(0)
  const [sorting, setSorting] = useState<SortingState>([])
  const [pageSize, setPageSize] = useTablePageSize()

  const commitSearch = () => {
    setCommittedSearch(search)
    setPage(0)
  }

  const { data } = useSuspenseQuery({
    queryKey: ["players", committedSearch, sorting, page, pageSize],
    queryFn: () =>
      SoccerService.readPlayers({
        skip: page * pageSize,
        limit: pageSize,
        nameSearch: committedSearch || undefined,
        ...toSortParams<(typeof SORTABLE_COLUMNS)[number]>(sorting),
      }),
  })

  const columns: ColumnDef<DataTableFeatures, PlayerPublic>[] = [
    {
      accessorKey: "name",
      header: "Name",
      cell: ({ row }) => (
        <div>
          {/* A real link, for new tabs and keyboard users. It stops the click
              so the row's own handler doesn't also navigate this tab. */}
          <Link
            to="/player/$playerId"
            params={{ playerId: row.original.id }}
            onClick={(e) => e.stopPropagation()}
            className="font-medium hover:underline"
          >
            {row.original.name}
          </Link>
          {row.original.nickname && (
            <div className="text-xs text-muted-foreground">
              {row.original.nickname}
            </div>
          )}
        </div>
      ),
    },
    {
      accessorKey: "nationality",
      header: "Nationality",
      cell: ({ row }) => (
        <span className="text-muted-foreground">
          {row.original.nationality ?? "—"}
        </span>
      ),
    },
    {
      accessorKey: "statsbomb_id",
      header: "StatsBomb ID",
      cell: ({ row }) => (
        <span className="font-mono text-xs text-muted-foreground">
          {row.original.statsbomb_id}
        </span>
      ),
    },
    {
      accessorKey: "match_count",
      header: "Matches",
      cell: ({ row }) => (
        <span className="font-mono text-xs">
          {row.original.match_count ?? 0}
        </span>
      ),
    },
  ]

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3 items-center">
        <SearchInput
          placeholder="Search player…"
          value={search}
          committedValue={committedSearch}
          onChange={setSearch}
          onCommit={commitSearch}
        />
        <span className="text-sm text-muted-foreground ml-auto">
          {data.count} players
        </span>
      </div>
      <DataTable
        columns={sortableOnly(columns, SORTABLE_COLUMNS)}
        data={data.data}
        onRowClick={(player) =>
          navigate({ to: "/player/$playerId", params: { playerId: player.id } })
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
