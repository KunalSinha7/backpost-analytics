import {
  createFileRoute,
  Outlet,
  redirect,
  useRouter,
} from "@tanstack/react-router"
import ErrorComponent from "@/components/Common/ErrorComponent"
import { Footer } from "@/components/Common/Footer"
import AppSidebar from "@/components/Sidebar/AppSidebar"
import { Button } from "@/components/ui/button"
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import { currentUserQueryOptions, isLoggedIn } from "@/hooks/useAuth"
import { isDeadSessionError, ServerUnreachableError } from "@/lib/session"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: async ({ context: { queryClient } }) => {
    if (!isLoggedIn()) {
      throw redirect({
        to: "/login",
      })
    }
    // A token's presence proves nothing (#46): confirm it still resolves to a
    // user before rendering, instead of showing a shell with no user in it.
    try {
      await queryClient.ensureQueryData({
        ...currentUserQueryOptions,
        retry: false,
      })
    } catch (error) {
      if (isDeadSessionError(error)) {
        localStorage.removeItem("access_token")
        queryClient.removeQueries({
          queryKey: currentUserQueryOptions.queryKey,
        })
        throw redirect({ to: "/login" })
      }
      throw new ServerUnreachableError(error)
    }
  },
  errorComponent: LayoutError,
})

function LayoutError({ error }: { error: unknown }) {
  return error instanceof ServerUnreachableError ? (
    <ServerUnavailable />
  ) : (
    <ErrorComponent />
  )
}

function ServerUnavailable() {
  const router = useRouter()
  return (
    <div
      className="flex min-h-screen flex-col items-center justify-center gap-4 p-4 text-center"
      data-testid="server-unavailable"
    >
      <h1 className="text-2xl font-bold">Can't reach the server</h1>
      <p className="text-muted-foreground">
        Your session is fine, but the backend didn't respond. Check that it is
        running, then try again.
      </p>
      <Button onClick={() => router.invalidate()}>Retry</Button>
    </div>
  )
}

function Layout() {
  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset>
        <header className="sticky top-0 z-10 flex h-16 shrink-0 items-center gap-2 border-b bg-background px-4">
          <SidebarTrigger className="-ml-1 text-muted-foreground" />
        </header>
        <main className="flex-1 p-6 md:p-8">
          <div className="mx-auto max-w-7xl">
            <Outlet />
          </div>
        </main>
        <Footer />
      </SidebarInset>
    </SidebarProvider>
  )
}

export default Layout
