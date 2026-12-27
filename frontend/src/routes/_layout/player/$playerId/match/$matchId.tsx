import {
  createFileRoute,
  Link,
  notFound,
  useNavigate,
} from "@tanstack/react-router"
import type { ColumnDef } from "@tanstack/react-table"
import { AxiosError } from "axios"

import type { PlayerStint } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import NotFound from "@/components/Common/NotFound"
import { eventColumns, visualizeEvent } from "@/components/Events/EventTable"
import { EventTypesTable, StatSections } from "@/components/Stats/StatTables"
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

function PlayerMatch() {
  const { playerId, matchId } = Route.useParams()
  const match = usePlayerMatch(playerId, matchId)
  const navigate = useNavigate()

  const links = (
    <nav aria-label="Related pages" className="flex gap-4 text-sm font-medium">
      <Link
        to="/player/$playerId"
        params={{ playerId }}
        className="underline-offset-4 hover:underline"
      >
        <span aria-hidden="true">←</span> All stats
      </Link>
      <Link
        to="/match/$matchId"
        params={{ matchId }}
        className="underline-offset-4 hover:underline"
      >
        Full match page
      </Link>
    </nav>
  )

  if (match == null)
    return (
      <div className="flex flex-col gap-3">
        <p className="text-sm text-muted-foreground">
          Stats for this match haven't been built yet.
        </p>
        {links}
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
    // Kept goal: the Goalkeeping section's minutes.
    ...(match.minutes_in_goal > 0
      ? [
          ["Minutes in goal", Math.round(match.minutes_in_goal)] as [
            string,
            number,
          ],
        ]
      : []),
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">
            <Link
              to="/team/$teamId"
              params={{ teamId: match.team_id }}
              className="hover:underline"
            >
              {match.team_name}
            </Link>{" "}
            <span className="font-mono">
              {hasScore
                ? `${match.team_score} – ${match.opponent_score}`
                : "vs"}
            </span>{" "}
            <Link
              to="/team/$teamId"
              params={{ teamId: match.opponent_id }}
              className="hover:underline"
            >
              {match.opponent_name}
            </Link>
          </h2>
          <p className="text-muted-foreground">
            {match.competition_name} — {match.season_name} · {match.match_date}{" "}
            · {match.is_home ? "Home" : "Away"}
          </p>
        </div>
        {links}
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

      <StatSections
        rows={[
          { id: "match", label: "This match", key_stats: match.key_stats },
        ]}
        modes={["total", "per_90"]}
      />

      <section className="flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Events by type</h3>
        <EventTypesTable
          stats={match.stats}
          countHeader="Count"
          rates={["per_90"]}
        />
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
