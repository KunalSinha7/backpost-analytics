import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"

interface EventDataBadgeProps {
  hasEvents: boolean
  coverage?: { withEvents: number; total: number }
}

export function EventDataBadge({ hasEvents, coverage }: EventDataBadgeProps) {
  if (!hasEvents) return null

  const badge = (
    <span className="inline-flex items-center rounded-sm border border-primary/30 bg-primary/10 px-1.5 py-0.5 text-[11px] font-medium leading-none text-primary">
      Events
    </span>
  )

  if (!coverage) return badge

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex">{badge}</span>
      </TooltipTrigger>
      <TooltipContent>
        Event data — {coverage.withEvents} of {coverage.total} matches
      </TooltipContent>
    </Tooltip>
  )
}
