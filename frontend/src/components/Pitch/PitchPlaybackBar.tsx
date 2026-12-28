import { Pause, Play, SkipBack, SkipForward } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Slider } from "@/components/ui/slider"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { BallTimeline, TrailStyle } from "@/lib/pitchAnimation"

export type PlaybackSpeed = 0.5 | 1 | 2

interface PitchPlaybackBarProps {
  timeline: BallTimeline
  colorByTeam: Record<string, string>
  currentTimeMs: number
  currentEventIndex: number
  currentClock: string
  isPlaying: boolean
  speed: PlaybackSpeed
  trailStyle: TrailStyle
  onTogglePlay: () => void
  onPrev: () => void
  onNext: () => void
  onSeek: (timeMs: number) => void
  onSpeedChange: (speed: PlaybackSpeed) => void
  onTrailStyleChange: (style: TrailStyle) => void
}

const SPEED_OPTIONS: PlaybackSpeed[] = [0.5, 1, 2]

export function PitchPlaybackBar({
  timeline,
  colorByTeam,
  currentTimeMs,
  currentEventIndex,
  currentClock,
  isPlaying,
  speed,
  trailStyle,
  onTogglePlay,
  onPrev,
  onNext,
  onSeek,
  onSpeedChange,
  onTrailStyleChange,
}: PitchPlaybackBarProps) {
  const hasEvents = timeline.segments.length > 0
  const maxMs = Math.max(1, timeline.totalDurationMs)
  const clampedMs = Math.max(0, Math.min(maxMs, currentTimeMs))

  return (
    <div className="mt-3 flex flex-col gap-2.5 border-b border-border pb-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="icon"
            className="size-8"
            aria-label="Previous event"
            disabled={!hasEvents}
            onClick={onPrev}
          >
            <SkipBack className="size-3.5" />
          </Button>
          <Button
            type="button"
            size="sm"
            className="h-8 gap-1.5 px-3"
            aria-label={isPlaying ? "Pause animation" : "Play animation"}
            disabled={!hasEvents}
            onClick={onTogglePlay}
          >
            {isPlaying ? (
              <Pause className="size-3.5" />
            ) : (
              <Play className="size-3.5" />
            )}
            <span>{isPlaying ? "Pause" : "Play"}</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="icon"
            className="size-8"
            aria-label="Next event"
            disabled={!hasEvents}
            onClick={onNext}
          >
            <SkipForward className="size-3.5" />
          </Button>
          <span className="ml-2 font-mono text-xs text-muted-foreground tabular-nums">
            {hasEvents
              ? `Event ${currentEventIndex + 1} / ${timeline.segments.length} · ${currentClock}`
              : "No events"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Tabs
            variant="segmented"
            value={String(speed)}
            onValueChange={(value) =>
              onSpeedChange(Number(value) as PlaybackSpeed)
            }
          >
            <TabsList aria-label="Playback speed">
              {SPEED_OPTIONS.map((option) => (
                <TabsTrigger
                  key={option}
                  value={String(option)}
                  className="px-2 text-xs tabular-nums"
                >
                  {option}×
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>

          <Select
            value={trailStyle}
            onValueChange={(value) => onTrailStyleChange(value as TrailStyle)}
          >
            <SelectTrigger
              size="sm"
              aria-label="Trail style"
              className="h-8 w-32 text-xs"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="fading">Fading tail</SelectItem>
              <SelectItem value="full">Full trail</SelectItem>
              <SelectItem value="active">Active only</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="relative pt-1">
        <Slider
          min={0}
          max={maxMs}
          step={10}
          value={[clampedMs]}
          disabled={!hasEvents}
          aria-label="Animation timeline scrubber"
          onValueChange={([value]) => onSeek(value)}
        />
        {hasEvents && (
          <div
            aria-hidden="true"
            className="pointer-events-none relative mt-1 h-1.5 w-full"
          >
            {timeline.segments.map((segment) => (
              <span
                key={segment.event.id}
                className="absolute top-0 h-1.5 w-[2px] -translate-x-1/2 rounded-full"
                style={{
                  left: `${(segment.startTimeMs / maxMs) * 100}%`,
                  backgroundColor: segment.isCut
                    ? "var(--foreground)"
                    : (colorByTeam[segment.event.team] ??
                      "var(--muted-foreground)"),
                }}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
