import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

interface FilterBarProps {
  children: ReactNode
  count?: ReactNode
  className?: string
}

export function FilterBar({ children, count, className }: FilterBarProps) {
  return (
    <div className={cn("flex flex-wrap items-center gap-2.5", className)}>
      {children}
      {count !== undefined && count !== null && (
        <span className="ml-auto text-xs text-muted-foreground tabular-nums">
          {count}
        </span>
      )}
    </div>
  )
}
