import { Link as RouterLink, useRouterState } from "@tanstack/react-router"
import { ChevronDown, LogOut, Menu, Settings, UserRound } from "lucide-react"
import { useState } from "react"
import { Appearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet"
import useAuth from "@/hooks/useAuth"
import { cn } from "@/lib/utils"

interface NavItem {
  label: string
  to: string
  matchExact?: boolean
  matchPrefixes?: string[]
}

const primaryNavItems: NavItem[] = [
  { label: "Competitions", to: "/soccer", matchExact: true },
  {
    label: "Matches",
    to: "/soccer/matches",
    matchPrefixes: ["/soccer/matches", "/match/"],
  },
  {
    label: "Players",
    to: "/soccer/players",
    matchPrefixes: ["/soccer/players", "/player/"],
  },
]

const superuserNavItems: NavItem[] = [
  { label: "Ingest", to: "/soccer/ingest", matchPrefixes: ["/soccer/ingest"] },
  { label: "Admin", to: "/admin", matchPrefixes: ["/admin"] },
]

function isNavItemActive(pathname: string, item: NavItem) {
  if (item.matchExact) {
    return pathname === item.to || pathname === `${item.to}/`
  }
  return (
    item.matchPrefixes?.some(
      (prefix) => pathname === prefix || pathname.startsWith(prefix),
    ) ?? pathname === item.to
  )
}

export function TopMasthead() {
  const { user: currentUser, logout } = useAuth()
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  })
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const navItems = currentUser?.is_superuser
    ? [...primaryNavItems, ...superuserNavItems]
    : primaryNavItems

  const displayName = currentUser?.full_name || currentUser?.email

  return (
    <header className="sticky top-0 z-20 h-14 border-b border-border bg-background/95 backdrop-blur-sm">
      <div className="mx-auto flex h-full w-full max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-2 md:gap-6">
          <Sheet open={mobileMenuOpen} onOpenChange={setMobileMenuOpen}>
            <SheetTrigger asChild>
              <Button
                variant="ghost"
                size="icon-sm"
                className="md:hidden"
                aria-label="Open navigation menu"
              >
                <Menu className="size-4" />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-72 gap-0 p-0">
              <SheetHeader className="border-b border-border px-4 py-3.5">
                <SheetTitle className="flex items-center">
                  <Logo variant="masthead" asLink={false} />
                  <span className="sr-only">Navigation</span>
                </SheetTitle>
              </SheetHeader>
              <nav aria-label="Mobile navigation" className="flex flex-col p-3">
                {navItems.map((item) => {
                  const active = isNavItemActive(pathname, item)
                  return (
                    <RouterLink
                      key={item.to}
                      to={item.to}
                      aria-current={active ? "page" : undefined}
                      onClick={() => setMobileMenuOpen(false)}
                      className={cn(
                        "rounded-sm px-3 py-2 text-sm transition-colors",
                        active
                          ? "bg-muted font-semibold text-foreground"
                          : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                      )}
                    >
                      {item.label}
                    </RouterLink>
                  )
                })}
              </nav>
            </SheetContent>
          </Sheet>

          <Logo variant="masthead" />

          <nav
            aria-label="Primary navigation"
            className="hidden items-center gap-6 text-sm md:flex"
          >
            {navItems.map((item) => {
              const active = isNavItemActive(pathname, item)
              return (
                <RouterLink
                  key={item.to}
                  to={item.to}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "whitespace-nowrap transition-colors",
                    active
                      ? "font-semibold text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {item.label}
                </RouterLink>
              )
            })}
          </nav>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <Appearance />

          {currentUser && (
            <DropdownMenu modal={false}>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="outline"
                  size="sm"
                  data-testid="user-menu"
                  className="max-w-48 gap-1.5 px-2.5"
                >
                  <UserRound className="size-4 text-muted-foreground" />
                  <span className="hidden truncate sm:inline">
                    {displayName}
                  </span>
                  <ChevronDown className="size-3.5 text-muted-foreground" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel className="font-normal">
                  <div className="flex flex-col space-y-0.5">
                    {currentUser.full_name && (
                      <p className="truncate text-sm font-medium text-popover-foreground">
                        {currentUser.full_name}
                      </p>
                    )}
                    <p className="truncate text-xs text-muted-foreground">
                      {currentUser.email}
                    </p>
                  </div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <RouterLink to="/settings">
                    <Settings />
                    Settings
                  </RouterLink>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={logout}>
                  <LogOut />
                  Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
        </div>
      </div>
    </header>
  )
}
