import { useSuspenseQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { Suspense } from "react"

import { SoccerService } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { SectionBlock } from "@/components/Common/SectionBlock"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useAuth from "@/hooks/useAuth"

export const Route = createFileRoute("/_layout/")({
  component: Dashboard,
  head: () => ({
    meta: [
      {
        title: "Matchday overview - The Backpost",
      },
    ],
  }),
})

function formatCount(count: number, singular: string, plural: string) {
  return `${count} ${count === 1 ? singular : plural}`
}

function MatchdaySkeleton() {
  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Matchday overview"
        subtitle={<Skeleton className="h-4 w-72" />}
      />
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="lg:col-span-8 flex flex-col gap-3">
          <Skeleton className="h-6 w-48" />
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
        <div className="lg:col-span-4 flex flex-col gap-3">
          <Skeleton className="h-6 w-40" />
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      </div>
    </div>
  )
}

function MatchdayContent() {
  const navigate = useNavigate()
  const { user: currentUser } = useAuth()

  const { data: recentMatches } = useSuspenseQuery({
    queryKey: ["matches", "recent-events"],
    queryFn: () =>
      SoccerService.readMatches({ skip: 0, limit: 8, hasEvents: true }),
  })

  const { data: competitionsData } = useSuspenseQuery({
    queryKey: ["competitions"],
    queryFn: () => SoccerService.readCompetitions({ skip: 0, limit: 500 }),
  })

  const { data: playersSummary } = useSuspenseQuery({
    queryKey: ["players", "count"],
    queryFn: () => SoccerService.readPlayers({ skip: 0, limit: 1 }),
  })

  const eventSeasons = competitionsData.data
    .filter((comp) => comp.has_events)
    .sort((a, b) => {
      const nameDiff = a.competition_name.localeCompare(b.competition_name)
      if (nameDiff !== 0) return nameDiff
      return b.season_name.localeCompare(a.season_name)
    })

  const eventSeasonCount = eventSeasons.length
  const eventMatchCount = recentMatches.count
  const playerCount = playersSummary.count

  const subtitle = `${formatCount(eventSeasonCount, "event-ready season", "event-ready seasons")} · ${formatCount(eventMatchCount, "analyzed match", "analyzed matches")} · ${formatCount(playerCount, "player", "players")}`

  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="Matchday overview" subtitle={subtitle} />

      {eventMatchCount === 0 ? (
        <div className="border-t border-b border-border py-10 text-sm text-muted-foreground">
          <p className="text-foreground font-medium">
            No analyzed matches loaded yet.
          </p>
          <p className="mt-1">
            {currentUser?.is_superuser ? (
              <>
                Event streams have not been ingested yet. Visit{" "}
                <Link
                  to="/soccer/ingest"
                  className="text-primary underline underline-offset-4 hover:text-primary/80"
                >
                  Ingest
                </Link>{" "}
                to load competition event data.
              </>
            ) : (
              <>
                Browse the loaded catalog under{" "}
                <Link
                  to="/soccer"
                  className="text-primary underline underline-offset-4 hover:text-primary/80"
                >
                  Competitions
                </Link>
                .
              </>
            )}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          <div className="lg:col-span-8 min-w-0">
            <SectionBlock
              title="Recent analyzed matches"
              right={
                <Link
                  to="/soccer/matches"
                  search={{ competitionSeasonId: undefined }}
                  className="text-xs font-medium text-muted-foreground hover:text-foreground hover:underline underline-offset-4"
                >
                  View all
                </Link>
              }
            >
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Date</TableHead>
                    <TableHead>Fixture</TableHead>
                    <TableHead className="text-right">Score</TableHead>
                    <TableHead className="text-right">Events</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {recentMatches.data.map((match) => {
                    const hasScore =
                      match.home_score != null && match.away_score != null
                    return (
                      <TableRow
                        key={match.id}
                        className="cursor-pointer"
                        onClick={() =>
                          navigate({
                            to: "/match/$matchId",
                            params: { matchId: match.id },
                          })
                        }
                      >
                        <TableCell className="text-xs text-muted-foreground tabular-nums">
                          {match.match_date}
                        </TableCell>
                        <TableCell>
                          <Link
                            to="/match/$matchId"
                            params={{ matchId: match.id }}
                            onClick={(e) => e.stopPropagation()}
                            className="font-medium hover:underline underline-offset-4"
                          >
                            {match.home_team}{" "}
                            <span className="text-muted-foreground font-normal">
                              vs
                            </span>{" "}
                            {match.away_team}
                          </Link>
                        </TableCell>
                        <TableCell className="text-right font-medium tabular-nums">
                          {hasScore
                            ? `${match.home_score} – ${match.away_score}`
                            : "—"}
                        </TableCell>
                        <TableCell className="text-right">
                          <Link
                            to="/match/$matchId/events"
                            params={{ matchId: match.id }}
                            onClick={(e) => e.stopPropagation()}
                            className="text-xs font-medium text-primary hover:underline underline-offset-4"
                          >
                            Events
                          </Link>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </SectionBlock>
          </div>

          <div className="lg:col-span-4 min-w-0">
            <SectionBlock title="Loaded competitions">
              {eventSeasons.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No event-ready seasons found.
                </p>
              ) : (
                <ul className="divide-y divide-border border-b border-border">
                  {eventSeasons.map((comp) => (
                    <li key={comp.id}>
                      <Link
                        to="/soccer/matches"
                        search={{ competitionSeasonId: comp.id }}
                        className="flex items-baseline justify-between gap-3 py-2.5 hover:bg-muted/50 px-1.5 -mx-1.5 transition-colors"
                      >
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-foreground truncate">
                            {comp.competition_name}
                          </div>
                          <div className="text-xs text-muted-foreground">
                            {comp.season_name}
                          </div>
                        </div>
                        <span className="shrink-0 text-xs font-medium text-primary tabular-nums">
                          {comp.event_match_count ?? 0}/{comp.match_count ?? 0}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </SectionBlock>
          </div>
        </div>
      )}
    </div>
  )
}

function Dashboard() {
  return (
    <Suspense fallback={<MatchdaySkeleton />}>
      <MatchdayContent />
    </Suspense>
  )
}
