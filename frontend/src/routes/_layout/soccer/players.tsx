import { createFileRoute } from "@tanstack/react-router"
import { PageHeader } from "@/components/Common/PageHeader"
import { PlayerTable } from "@/components/Players/PlayerTable"

export const Route = createFileRoute("/_layout/soccer/players")({
  component: PlayersPage,
  head: () => ({ meta: [{ title: "Players - The Backpost" }] }),
})

function PlayersPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Players"
        subtitle="Browse players from all competitions"
      />
      <PlayerTable />
    </div>
  )
}
