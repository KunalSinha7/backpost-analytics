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
import { teamQueryOptions, useTeam } from "@/hooks/useTeam"

export const Route = createFileRoute("/_layout/team/$teamId")({
  loader: async ({ context: { queryClient }, params: { teamId } }) => {
    try {
      return await queryClient.ensureQueryData(teamQueryOptions(teamId))
    } catch (error) {
      // 422: the id in the path isn't a UUID.
      const status = error instanceof AxiosError && error.response?.status
      if (status === 404 || status === 422) throw notFound()
      throw error
    }
  },
  component: TeamLayout,
  errorComponent: TeamError,
  notFoundComponent: NotFound,
  head: ({ loaderData }) => ({
    meta: [
      {
        title: loaderData
          ? `${loaderData.name} - The Backpost`
          : "Team - The Backpost",
      },
    ],
  }),
})

function TeamError() {
  const router = useRouter()
  // The stats and match queries suspend too; without this reset a failed one
  // rethrows its cached error after Retry.
  const { reset } = useQueryErrorResetBoundary()
  useEffect(() => {
    reset()
  }, [reset])
  return <ErrorComponent onRetry={() => router.invalidate()} />
}

function TeamLayout() {
  const { teamId } = Route.useParams()
  const team = useTeam(teamId)

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">
          <Link
            to="/team/$teamId"
            params={{ teamId }}
            className="hover:underline"
          >
            {team.name}
          </Link>
        </h1>
        {(team.country_name || team.gender) && (
          <p className="text-muted-foreground">
            {[team.country_name, team.gender].filter(Boolean).join(" · ")}
          </p>
        )}
      </div>
      {/* Keyed so page state (paging, the chosen season) resets on
          team → team. */}
      <Outlet key={teamId} />
    </div>
  )
}
