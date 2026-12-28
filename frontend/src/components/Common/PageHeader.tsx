import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

interface PageHeaderProps {
  breadcrumb?: ReactNode
  title: ReactNode
  subtitle?: ReactNode
  right?: ReactNode
  className?: string
}

export function PageHeader({
  breadcrumb,
  title,
  subtitle,
  right,
  className,
}: PageHeaderProps) {
  return (
    <header
      className={cn(
        "flex flex-wrap items-end justify-between gap-4 pb-5 border-b border-border",
        className,
      )}
    >
      <div className="min-w-0">
        {breadcrumb && (
          <div className="text-xs text-muted-foreground mb-1.5">
            {breadcrumb}
          </div>
        )}
        <h1 className="text-2xl sm:text-3xl font-bold tracking-[-0.03em] leading-tight text-foreground">
          {title}
        </h1>
        {subtitle && (
          <div className="text-sm text-muted-foreground mt-1">{subtitle}</div>
        )}
      </div>
      {right && <div className="shrink-0">{right}</div>}
    </header>
  )
}
