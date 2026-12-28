import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

export interface MetricStripItem {
  label: string
  value: ReactNode
  accent?: boolean
}

interface MetricStripProps {
  items: MetricStripItem[]
  className?: string
}

export function MetricStrip({ items, className }: MetricStripProps) {
  return (
    <dl
      className={cn(
        "flex flex-wrap items-baseline gap-x-7 gap-y-2 tabular-nums",
        className,
      )}
    >
      {items.map((item) => (
        <div key={item.label} className="flex flex-col gap-0.5">
          <dt className="text-xs text-muted-foreground">{item.label}</dt>
          <dd
            className={cn(
              "text-lg font-semibold leading-tight text-foreground",
              item.accent && "text-primary",
            )}
          >
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  )
}
