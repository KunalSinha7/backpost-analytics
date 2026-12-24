import { useSuspenseQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { useState } from "react"
import type { LineupPublic } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { Input } from "@/components/ui/input"

const columns: ColumnDef<DataTableFeatures, LineupPublic>[] = [
  {
    accessorKey: "jersey_number",
    header: "#",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-medium w-6 inline-block">
        {row.original.jersey_number}
      </span>
    ),
  },
  {
    accessorKey: "player_name",
    header: "Player",
    cell: ({ row }) => (
      // The player's page for this match, not their season.
      <Link
        to="/player/$playerId/match/$matchId"
        params={{
          playerId: row.original.player_id,
          matchId: row.original.match_id,
        }}
        className="font-medium hover:underline"
      >
        {row.original.player_name}
      </Link>
    ),
  },
  {
    accessorKey: "player_nickname",
    header: "Nickname",
    cell: ({ row }) => (
      <span className="text-muted-foreground text-xs">
        {row.original.player_nickname ?? "—"}
      </span>
    ),
  },
  {
    accessorKey: "country_name",
    header: "Nationality",
    cell: ({ row }) => (
      <span className="text-muted-foreground text-xs">
        {row.original.country_name ?? "—"}
      </span>
    ),
  },
]

interface TeamPanelProps {
  teamName: string
  players: LineupPublic[]
}

function TeamPanel({ teamName, players }: TeamPanelProps) {
  const starters = players.filter((p) => p.started)
  const bench = players.filter((p) => !p.started)
  const hasStartedData = starters.length > 0

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-sm">{teamName}</h3>
        <span className="text-xs text-muted-foreground">
          {players.length} players
        </span>
      </div>

      {hasStartedData ? (
        <>
          <div>
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-1">
              Starting XI ({starters.length})
            </p>
            <DataTable
              columns={columns}
              data={starters}
              pageSize={starters.length}
            />
          </div>
          {bench.length > 0 && (
            <div>
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-1">
                Bench ({bench.length})
              </p>
              <DataTable
                columns={columns}
                data={bench}
                pageSize={bench.length}
              />
            </div>
          )}
        </>
      ) : (
        <DataTable columns={columns} data={players} pageSize={players.length} />
      )}
    </div>
  )
}

interface LineupTableProps {
  matchId: string
}

export function LineupTable({ matchId }: LineupTableProps) {
  const { data } = useSuspenseQuery({
    queryKey: ["lineups", matchId],
    queryFn: () => SoccerService.readLineups({ matchId }),
  })

  const [playerSearch, setPlayerSearch] = useState("")

  if (data.count === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No lineup data for this match. Re-run "Ingest Events" to fetch lineups.
      </p>
    )
  }

  const searchLower = playerSearch.toLowerCase()
  const byTeam = data.data
    .filter(
      (p) =>
        playerSearch === "" ||
        p.player_name.toLowerCase().includes(searchLower),
    )
    .reduce<Record<string, LineupPublic[]>>((acc, p) => {
      const team = p.team_name ?? "Unknown"
      if (!acc[team]) acc[team] = []
      acc[team].push(p)
      return acc
    }, {})

  const teams = Object.entries(byTeam).sort(([a], [b]) => a.localeCompare(b))

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <Input
          placeholder="Search player…"
          value={playerSearch}
          onChange={(e) => setPlayerSearch(e.target.value)}
          className="w-64 h-8 text-sm"
        />
        {playerSearch && (
          <button
            type="button"
            onClick={() => setPlayerSearch("")}
            className="text-xs text-muted-foreground hover:text-foreground underline"
          >
            Clear
          </button>
        )}
      </div>
      <div className="grid grid-cols-2 gap-6">
        {teams.map(([teamName, players]) => (
          <TeamPanel key={teamName} teamName={teamName} players={players} />
        ))}
      </div>
    </div>
  )
}
