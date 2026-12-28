import { createFileRoute } from "@tanstack/react-router"
import { PageHeader } from "@/components/Common/PageHeader"
import { MatchTable } from "@/components/Matches/MatchTable"

export const Route = createFileRoute("/_layout/soccer/matches")({
  validateSearch: (search: Record<string, unknown>) => ({
    competitionSeasonId:
      typeof search.competitionSeasonId === "string"
        ? search.competitionSeasonId
        : undefined,
  }),
  component: MatchesPage,
  head: () => ({ meta: [{ title: "Matches - The Backpost" }] }),
})

function MatchesPage() {
  const { competitionSeasonId } = Route.useSearch()
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Matches" subtitle="Browse matches by competition" />
      <MatchTable initialCompetitionSeasonId={competitionSeasonId} />
    </div>
  )
}
