import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query"
import { createRouter, RouterProvider } from "@tanstack/react-router"
import { AxiosError } from "axios"
import { StrictMode } from "react"
import ReactDOM from "react-dom/client"
import { client } from "./client/client.gen"
import { ThemeProvider } from "./components/theme-provider"
import { Toaster } from "./components/ui/sonner"
import { TooltipProvider } from "./components/ui/tooltip"
import { isDeadSessionError } from "./lib/session"
import "./index.css"
import { routeTree } from "./routeTree.gen"

client.setConfig({
  baseURL: import.meta.env.VITE_API_URL ?? "",
  auth: () => localStorage.getItem("access_token") || "",
})

const endSession = () => {
  localStorage.removeItem("access_token")
  window.location.href = "/login"
}

const handleApiError = (error: Error) => {
  if (
    error instanceof AxiosError &&
    [401, 403].includes(error.response?.status ?? 0)
  ) {
    endSession()
  }
}
const queryClient = new QueryClient({
  queryCache: new QueryCache({
    // /users/me failing with 404/400 also means the session is dead (user
    // deleted or deactivated). On first load (no data yet) the _layout guard
    // owns that and redirects in-app; here we only catch a background refetch
    // failing mid-session, so the two never race (#46).
    onError: (error, query) => {
      if (query.queryKey[0] === "currentUser") {
        if (query.state.data !== undefined && isDeadSessionError(error)) {
          endSession()
        }
      } else {
        handleApiError(error)
      }
    },
  }),
  mutationCache: new MutationCache({
    onError: handleApiError,
  }),
})

const router = createRouter({ routeTree, context: { queryClient } })
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router
  }
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider defaultTheme="dark" storageKey="vite-ui-theme">
      <QueryClientProvider client={queryClient}>
        <TooltipProvider>
          <RouterProvider router={router} />
          <Toaster richColors closeButton />
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  </StrictMode>,
)
