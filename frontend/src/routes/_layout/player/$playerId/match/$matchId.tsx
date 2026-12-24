import {
  createFileRoute,
  Link,
  notFound,
  useNavigate,
} from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { AxiosError } from "axios"

import type { PlayerStatLine, PlayerStint } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import NotFound from "@/components/Common/NotFound"
import { eventColumns, visualizeEvent } from "@/components/Events/EventTable"
import { playerMatchQueryOptions, usePlayerMatch } from "@/hooks/usePlayer"

export const Route = createFileRoute(
  "/_layout/player/$playerId/match/$matchId",
)({
  loader: async ({
    context: { queryClient },
    params: { playerId, matchId },
  }) => {
    try {
      return await queryClient.ensureQueryData(
        playerMatchQueryOptions(playerId, matchId),
      )
    } catch (error) {
      // 404: no such match, or the player isn't in its lineup.
      // 422: the id in the path isn't a UUID.
      const status = error instanceof AxiosError && error.response?.status
      if (status === 404 || status === 422) throw notFound()
      throw error
    }
  },
  component: PlayerMatch,
  notFoundComponent: NotFound,
  head: ({ loaderData }) => ({
    meta: [
      {
        title: loaderData
          ? `${loaderData.player_name}: ${loaderData.team_name} vs ${loaderData.opponent_name} - The Backpost`
          : "Player match - The Backpost",
      },
    ],
  }),
})

// Stint times are seconds from kick-off, across periods.
const minute = (seconds: number) => `${Math.floor(seconds / 60)}'`

const stintColumns: ColumnDef<DataTableFeatures, PlayerStint>[] = [
  { accessorKey: "position", header: "Position" },
  {
    id: "on",
    header: "On",
    cell: ({ row }) => (
      <span className="font-mono text-xs">
        {minute(row.original.from_seconds)} (P{row.original.from_period})
      </span>
    ),
  },
  {
    id: "off",
    header: "Off",
    cell: ({ row }) => (
      <span className="font-mono text-xs">
        {minute(row.original.to_seconds)} (P{row.original.to_period})
      </span>
    ),
  },
  { accessorKey: "start_reason", header: "Start reason" },
  { accessorKey: "end_reason", header: "End reason" },
]

const statColumns: ColumnDef<DataTableFeatures, PlayerStatLine>[] = [
  { accessorKey: "type_name", header: "Event type" },
  {
    accessorKey: "count",
    header: "Count",
    cell: ({ row }) => (
      <span className="font-mono text-xs">{row.original.count}</span>
    ),
  },
  {
    accessorKey: "per_90",
    header: "Per 90",
    cell: ({ row }) => (
      <span className="font-mono text-xs">
        {row.original.per_90.toFixed(2)}
      </span>
    ),
  },
]

function PlayerMatch() {
  const { playerId, matchId } = Route.useParams()
  const match = usePlayerMatch(playerId, matchId)
  const navigate = useNavigate()

  const fullMatch = (
    <Link
      to="/match/$matchId"
      params={{ matchId }}
      className="text-sm font-medium underline-offset-4 hover:underline"
    >
      Full match page
    </Link>
  )

  if (match == null)
    return (
      <div className="flex flex-col gap-3">
        <p className="text-sm text-muted-foreground">
          Stats for this match haven't been built yet.
        </p>
        {fullMatch}
      </div>
    )

  const hasScore = match.team_score != null && match.opponent_score != null
  const details: [string, string | number][] = [
    [
      "Started",
      match.started ? "Yes" : match.appeared ? "No (substitute)" : "Unused",
    ],
    ["Jersey", match.jersey_number],
    ["Minutes", Math.round(match.minutes_played)],
    ["xG", match.xg.toFixed(2)],
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">
            {match.team_name}{" "}
            <span className="font-mono">
              {hasScore
                ? `${match.team_score} – ${match.opponent_score}`
                : "vs"}
            </span>{" "}
            {match.opponent_name}
          </h2>
          <p className="text-muted-foreground">
            {match.competition_name} — {match.season_name} · {match.match_date}{" "}
            · {match.is_home ? "Home" : "Away"}
          </p>
        </div>
        {fullMatch}
      </div>

      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        {details.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {label}
            </dt>
            <dd className="text-sm">{value}</dd>
          </div>
        ))}
      </dl>

      <section className="flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Stints</h3>
        {match.stints.length ? (
          <DataTable
            columns={stintColumns}
            data={match.stints}
            pageSize={match.stints.length}
            enableSorting={false}
          />
        ) : (
          <p className="text-sm text-muted-foreground">
            Didn't come on in this match.
          </p>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Stats</h3>
        {match.stats.length ? (
          <DataTable
            columns={statColumns}
            data={match.stats}
            pageSize={match.stats.length}
          />
        ) : (
          <p className="text-sm text-muted-foreground">No events recorded.</p>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Events</h3>
        {match.events.length ? (
          <DataTable
            columns={eventColumns}
            data={match.events}
            onRowClick={(event) => navigate(visualizeEvent(matchId, event))}
          />
        ) : (
          <p className="text-sm text-muted-foreground">No events recorded.</p>
        )}
      </section>
    </div>
  )
}
