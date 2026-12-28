import { useQueryErrorResetBoundary } from "@tanstack/react-query"
import {
  createFileRoute,
  Link,
  notFound,
  Outlet,
  useRouter,
} from "@tanstack/react-router"
import { AxiosError } from "axios"
import { useEffect } from "react"

import ErrorComponent from "@/components/Common/ErrorComponent"
import NotFound from "@/components/Common/NotFound"
import { PageHeader } from "@/components/Common/PageHeader"
import { matchQueryOptions, useMatch } from "@/hooks/useMatch"

export const Route = createFileRoute("/_layout/match/$matchId")({
  loader: async ({ context: { queryClient }, params: { matchId } }) => {
    try {
      return await queryClient.ensureQueryData(matchQueryOptions(matchId))
    } catch (error) {
      // 422: the id in the path isn't a UUID.
      const status = error instanceof AxiosError && error.response?.status
      if (status === 404 || status === 422) throw notFound()
      throw error
    }
  },
  component: MatchLayout,
  errorComponent: MatchError,
  notFoundComponent: NotFound,
  head: ({ loaderData }) => ({
    meta: [
      {
        title: loaderData
          ? `${loaderData.home_team} vs ${loaderData.away_team} - The Backpost`
          : "Match - The Backpost",
      },
    ],
  }),
})

function MatchError() {
  const router = useRouter()
  // Tab queries (lineups, events) suspend too; without this reset a failed
  // one rethrows its cached error after Retry.
  const { reset } = useQueryErrorResetBoundary()
  useEffect(() => {
    reset()
  }, [reset])
  return <ErrorComponent onRetry={() => router.invalidate()} />
}

const SECTIONS = [
  { label: "Overview", to: "/match/$matchId", exact: true },
  { label: "Events", to: "/match/$matchId/events", exact: false },
  { label: "Visualize", to: "/match/$matchId/visualize", exact: false },
] as const

function MatchLayout() {
  const { matchId } = Route.useParams()
  const match = useMatch(matchId)
  const hasScore = match.home_score != null && match.away_score != null

  return (
    <div className="flex flex-col gap-5 min-w-0">
      <PageHeader
        className="border-b-0 pb-0"
        breadcrumb={
          <span className="inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
            <Link
              to="/soccer/matches"
              search={{ competitionSeasonId: match.competition_season_id }}
              className="hover:text-foreground hover:underline"
            >
              {match.competition_name} — {match.season_name}
            </Link>
            {match.match_week != null && (
              <>
                <span aria-hidden="true">/</span>
                <span>Matchweek {match.match_week}</span>
              </>
            )}
            <span aria-hidden="true">·</span>
            <span className="tabular-nums">{match.match_date}</span>
            {match.stadium && (
              <>
                <span aria-hidden="true">·</span>
                <span>{match.stadium}</span>
              </>
            )}
          </span>
        }
        title={
          <span className="inline-flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <Link
              to="/team/$teamId"
              params={{ teamId: match.home_team_id }}
              className="hover:underline"
            >
              {match.home_team}
            </Link>
            <span className="tabular-nums text-primary font-bold">
              {hasScore ? `${match.home_score} – ${match.away_score}` : "vs"}
            </span>
            <Link
              to="/team/$teamId"
              params={{ teamId: match.away_team_id }}
              className="font-normal text-muted-foreground hover:text-foreground hover:underline"
            >
              {match.away_team}
            </Link>
          </span>
        }
      />
      <nav
        aria-label="Match sections"
        className="flex items-center gap-6 border-b border-border"
      >
        {SECTIONS.map((s) => (
          <Link
            key={s.to}
            to={s.to}
            params={{ matchId }}
            activeOptions={{ exact: s.exact }}
            className="-mb-px border-b-2 border-transparent px-0 py-2.5 text-sm font-medium whitespace-nowrap text-muted-foreground hover:text-foreground data-[status=active]:border-foreground data-[status=active]:text-foreground data-[status=active]:font-semibold transition-colors focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 rounded-none"
          >
            {s.label}
          </Link>
        ))}
      </nav>
      {/* Keyed so filters and other page state reset on match → match. */}
      <Outlet key={matchId} />
    </div>
  )
}
