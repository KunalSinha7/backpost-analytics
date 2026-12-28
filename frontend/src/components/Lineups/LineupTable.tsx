import { useSuspenseQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { X } from "lucide-react"
import { useState } from "react"
import type { LineupPublic } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { FilterBar } from "@/components/Common/FilterBar"
import { SectionBlock } from "@/components/Common/SectionBlock"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

const columns: ColumnDef<DataTableFeatures, LineupPublic>[] = [
  {
    accessorKey: "jersey_number",
    header: "#",
    cell: ({ row }) => (
      <span className="tabular-nums text-xs font-medium text-muted-foreground w-6 inline-block">
        {row.original.jersey_number}
      </span>
    ),
  },
  {
    accessorKey: "player_name",
    header: "Player",
    cell: ({ row }) => (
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

function getTeamSortRank(
  teamName: string,
  homeTeamName?: string,
  awayTeamName?: string,
): number {
  if (homeTeamName && teamName === homeTeamName) return 0
  if (awayTeamName && teamName === awayTeamName) return 1
  return 2
}

interface TeamPanelProps {
  teamName: string
  players: LineupPublic[]
}

function TeamPanel({ teamName, players }: TeamPanelProps) {
  const starters = players.filter((p) => p.started)
  const bench = players.filter((p) => !p.started)
  const hasStartedData = starters.length > 0

  return (
    <SectionBlock
      title={teamName}
      headingLevel="h3"
      className="min-w-0"
      right={
        <span className="text-xs text-muted-foreground tabular-nums">
          {players.length} {players.length === 1 ? "player" : "players"}
        </span>
      }
    >
      <div className="flex flex-col gap-5 min-w-0">
        {hasStartedData ? (
          <>
            <div className="min-w-0">
              <p className="text-xs font-medium text-muted-foreground tabular-nums mb-1.5">
                Starting XI ({starters.length})
              </p>
              <DataTable
                columns={columns}
                data={starters}
                pageSize={starters.length}
              />
            </div>
            {bench.length > 0 && (
              <div className="min-w-0">
                <p className="text-xs font-medium text-muted-foreground tabular-nums mb-1.5">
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
          <DataTable
            columns={columns}
            data={players}
            pageSize={players.length}
          />
        )}
      </div>
    </SectionBlock>
  )
}

interface LineupTableProps {
  matchId: string
  homeTeamName?: string
  awayTeamName?: string
}

export function LineupTable({
  matchId,
  homeTeamName,
  awayTeamName,
}: LineupTableProps) {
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
  const filteredPlayers = data.data.filter(
    (p) =>
      playerSearch === "" || p.player_name.toLowerCase().includes(searchLower),
  )

  const byTeam = filteredPlayers.reduce<Record<string, LineupPublic[]>>(
    (acc, p) => {
      const team = p.team_name ?? "Unknown"
      if (!acc[team]) acc[team] = []
      acc[team].push(p)
      return acc
    },
    {},
  )

  const teams = Object.entries(byTeam).sort(([a], [b]) => {
    const rankDifference =
      getTeamSortRank(a, homeTeamName, awayTeamName) -
      getTeamSortRank(b, homeTeamName, awayTeamName)
    return rankDifference !== 0 ? rankDifference : a.localeCompare(b)
  })

  return (
    <div className="flex flex-col gap-5 min-w-0">
      <FilterBar
        count={`${filteredPlayers.length} of ${data.count} ${data.count === 1 ? "player" : "players"}`}
      >
        <div className="relative flex items-center">
          <Input
            placeholder="Search player…"
            value={playerSearch}
            onChange={(e) => setPlayerSearch(e.target.value)}
            className="w-64 h-8 pr-8 text-sm"
          />
          {playerSearch && (
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="Clear search"
              onClick={() => setPlayerSearch("")}
              className="absolute right-0.5 h-7 w-7 text-muted-foreground hover:text-foreground"
            >
              <X className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </FilterBar>
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
        {teams.map(([teamName, players]) => (
          <TeamPanel key={teamName} teamName={teamName} players={players} />
        ))}
      </div>
    </div>
  )
}
