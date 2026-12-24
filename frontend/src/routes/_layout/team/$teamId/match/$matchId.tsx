import { createFileRoute, Link, notFound } from "@tanstack/react-router"
import { AxiosError } from "axios"

import NotFound from "@/components/Common/NotFound"
import { EventTypesTable, KeyStatsTable } from "@/components/Stats/StatTables"
import { teamMatchQueryOptions, useTeamMatch } from "@/hooks/useTeam"

export const Route = createFileRoute("/_layout/team/$teamId/match/$matchId")({
  loader: async ({ context: { queryClient }, params: { teamId, matchId } }) => {
    try {
      return await queryClient.ensureQueryData(
        teamMatchQueryOptions(teamId, matchId),
      )
    } catch (error) {
      // 404: no such match, or the team didn't play in it.
      // 422: the id in the path isn't a UUID.
      const status = error instanceof AxiosError && error.response?.status
      if (status === 404 || status === 422) throw notFound()
      throw error
    }
  },
  component: TeamMatch,
  notFoundComponent: NotFound,
  head: ({ loaderData }) => ({
    meta: [
      {
        title: loaderData
          ? `${loaderData.team_name} vs ${loaderData.opponent_name} - The Backpost`
          : "Team match - The Backpost",
      },
    ],
  }),
})

function TeamMatch() {
  const { teamId, matchId } = Route.useParams()
  const match = useTeamMatch(teamId, matchId)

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

  const hasScore = match.goals_for != null && match.goals_against != null
  const details: [string, string][] = [
    ["Result", match.result ?? "—"],
    ["xG", match.xg_for.toFixed(2)],
    ["xG against", match.xg_against.toFixed(2)],
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">
            {match.team_name}{" "}
            <span className="font-mono">
              {hasScore ? `${match.goals_for} – ${match.goals_against}` : "vs"}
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
        <h3 className="text-lg font-semibold">Key stats</h3>
        <KeyStatsTable stats={match.key_stats} countHeader="Count" rates={[]} />
      </section>

      <section className="flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Events by type</h3>
        <EventTypesTable stats={match.stats} countHeader="Count" rates={[]} />
      </section>
    </div>
  )
}
