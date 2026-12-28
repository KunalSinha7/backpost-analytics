import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

interface SectionBlockProps {
  title: ReactNode
  subtitle?: ReactNode
  right?: ReactNode
  children: ReactNode
  className?: string
  headingLevel?: "h2" | "h3"
}

export function SectionBlock({
  title,
  subtitle,
  right,
  children,
  className,
  headingLevel = "h2",
}: SectionBlockProps) {
  const Heading = headingLevel

  return (
    <section className={cn("min-w-0", className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-3 pb-2 border-b border-border mb-4">
        <div className="min-w-0">
          <Heading className="text-base font-semibold tracking-[-0.015em] text-foreground">
            {title}
          </Heading>
          {subtitle && (
            <p className="text-xs text-muted-foreground mt-0.5">{subtitle}</p>
          )}
        </div>
        {right && <div className="shrink-0">{right}</div>}
      </div>
      {children}
    </section>
  )
}
