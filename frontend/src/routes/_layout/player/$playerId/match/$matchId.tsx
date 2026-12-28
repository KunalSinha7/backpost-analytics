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
import {
  MetricStrip,
  type MetricStripItem,
} from "@/components/Common/MetricStrip"
import NotFound from "@/components/Common/NotFound"
import { SectionBlock } from "@/components/Common/SectionBlock"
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
  const details: MetricStripItem[] = [
    {
      label: "Started",
      value: match.started
        ? "Yes"
        : match.appeared
          ? "No (substitute)"
          : "Unused",
    },
    { label: "Jersey", value: match.jersey_number },
    { label: "Minutes", value: Math.round(match.minutes_played) },
    ...(match.minutes_in_goal > 0
      ? [
          {
            label: "Minutes in goal",
            value: Math.round(match.minutes_in_goal),
          },
        ]
      : []),
  ]

  return (
    <div className="flex flex-col gap-7 min-w-0">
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
            <span className="tabular-nums text-primary font-bold">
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
          <p className="text-sm text-muted-foreground mt-0.5">
            {match.competition_name} — {match.season_name} · {match.match_date}{" "}
            · {match.is_home ? "Home" : "Away"}
          </p>
        </div>
        {links}
      </div>

      <MetricStrip items={details} className="pb-5 border-b border-border" />

      <SectionBlock headingLevel="h3" title="Stints">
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
      </SectionBlock>

      <StatSections
        rows={[
          { id: "match", label: "This match", key_stats: match.key_stats },
        ]}
        modes={["total", "per_90"]}
      />

      <SectionBlock headingLevel="h3" title="Events by type">
        <EventTypesTable
          stats={match.stats}
          countHeader="Count"
          rates={["per_90"]}
        />
      </SectionBlock>

      <SectionBlock headingLevel="h3" title="Events">
        {match.events.length ? (
          <DataTable
            columns={eventColumns}
            data={match.events}
            onRowClick={(event) => navigate(visualizeEvent(matchId, event))}
          />
        ) : (
          <p className="text-sm text-muted-foreground">No events recorded.</p>
        )}
      </SectionBlock>
    </div>
  )
}
