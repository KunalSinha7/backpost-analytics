import { createFileRoute, Link, notFound } from "@tanstack/react-router"
import { AxiosError } from "axios"

import NotFound from "@/components/Common/NotFound"
import { EventTypesTable, StatSections } from "@/components/Stats/StatTables"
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

  const links = (
    <nav aria-label="Related pages" className="flex gap-4 text-sm font-medium">
      <Link
        to="/team/$teamId"
        params={{ teamId }}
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

  const hasScore = match.goals_for != null && match.goals_against != null
  const details: [string, string][] = [["Result", match.result ?? "—"]]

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

      <StatSections
        rows={[
          { id: "match", label: "This match", key_stats: match.key_stats },
        ]}
        modes={["total"]}
        overview={[]}
      />

      <section className="flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Events by type</h3>
        <EventTypesTable stats={match.stats} countHeader="Count" rates={[]} />
      </section>
    </div>
  )
}
