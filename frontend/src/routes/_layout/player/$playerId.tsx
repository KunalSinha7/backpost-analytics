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
import { playerQueryOptions, usePlayer } from "@/hooks/usePlayer"

export const Route = createFileRoute("/_layout/player/$playerId")({
  loader: async ({ context: { queryClient }, params: { playerId } }) => {
    try {
      return await queryClient.ensureQueryData(playerQueryOptions(playerId))
    } catch (error) {
      // 422: the id in the path isn't a UUID.
      const status = error instanceof AxiosError && error.response?.status
      if (status === 404 || status === 422) throw notFound()
      throw error
    }
  },
  component: PlayerLayout,
  errorComponent: PlayerError,
  notFoundComponent: NotFound,
  head: ({ loaderData }) => ({
    meta: [
      {
        title: loaderData
          ? `${loaderData.name} - The Backpost`
          : "Player - The Backpost",
      },
    ],
  }),
})

function PlayerError() {
  const router = useRouter()
  // The stats and match queries suspend too; without this reset a failed one
  // rethrows its cached error after Retry.
  const { reset } = useQueryErrorResetBoundary()
  useEffect(() => {
    reset()
  }, [reset])
  return <ErrorComponent onRetry={() => router.invalidate()} />
}

function PlayerLayout() {
  const { playerId } = Route.useParams()
  const player = usePlayer(playerId)

  return (
    <div className="flex flex-col gap-6 min-w-0">
      <PageHeader
        breadcrumb={
          <Link
            to="/soccer/players"
            className="hover:text-foreground transition-colors"
          >
            Players
          </Link>
        }
        title={player.name}
        subtitle={
          [player.nickname, player.nationality].filter(Boolean).join(" · ") ||
          "—"
        }
      />
      {/* Keyed so page state (paging, the chosen season) resets on
          player → player. */}
      <Outlet key={playerId} />
    </div>
  )
}
