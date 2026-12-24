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

// Styled like the shadcn tabs, but these are links between pages.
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
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">
          <Link
            to="/team/$teamId"
            params={{ teamId: match.home_team_id }}
            className="hover:underline"
          >
            {match.home_team}
          </Link>{" "}
          <span className="font-mono">
            {hasScore ? `${match.home_score} – ${match.away_score}` : "vs"}
          </span>{" "}
          <Link
            to="/team/$teamId"
            params={{ teamId: match.away_team_id }}
            className="hover:underline"
          >
            {match.away_team}
          </Link>
        </h1>
        <p className="text-muted-foreground">
          {match.competition_name} — {match.season_name} · {match.match_date}
        </p>
      </div>
      <nav
        aria-label="Match sections"
        className="bg-muted text-muted-foreground inline-flex h-9 w-fit items-center rounded-lg p-[3px]"
      >
        {SECTIONS.map((s) => (
          <Link
            key={s.to}
            to={s.to}
            params={{ matchId }}
            activeOptions={{ exact: s.exact }}
            className="text-foreground dark:text-muted-foreground data-[status=active]:bg-background dark:data-[status=active]:text-foreground dark:data-[status=active]:border-input dark:data-[status=active]:bg-input/30 data-[status=active]:shadow-sm focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:outline-ring inline-flex h-[calc(100%-1px)] items-center justify-center rounded-md border border-transparent px-2 py-1 text-sm font-medium whitespace-nowrap transition-[color,box-shadow] focus-visible:ring-[3px] focus-visible:outline-1"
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
