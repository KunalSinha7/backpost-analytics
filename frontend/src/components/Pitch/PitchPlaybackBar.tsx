import { Pause, Play, SkipBack, SkipForward } from "lucide-react"
import { useMemo } from "react"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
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
import type { Player360Options } from "@/lib/pitchPlayers360"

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
  has360Frames?: boolean
  hasShotFreezeFrames?: boolean
  playerOptions?: Player360Options
  onPlayerOptionsChange?: (options: Player360Options) => void
  triggerEventId?: string | null
}

const SPEED_OPTIONS: PlaybackSpeed[] = [0.5, 1, 2]
const MAX_SCRUBBER_TICKS = 200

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
  has360Frames = false,
  hasShotFreezeFrames = false,
  playerOptions,
  onPlayerOptionsChange,
  triggerEventId = null,
}: PitchPlaybackBarProps) {
  const hasEvents = timeline.segments.length > 0
  const maxMs = Math.max(1, timeline.totalDurationMs)
  const clampedMs = Math.max(0, Math.min(maxMs, currentTimeMs))
  const showPlayerControls =
    Boolean(playerOptions && onPlayerOptionsChange) &&
    (has360Frames || hasShotFreezeFrames)

  const scrubberTicks = useMemo(() => {
    const { segments } = timeline
    if (segments.length <= MAX_SCRUBBER_TICKS) return segments
    const stride = Math.ceil(segments.length / MAX_SCRUBBER_TICKS)
    const ticks = []
    let hasTrigger = false
    for (let i = 0; i < segments.length; i += stride) {
      const seg = segments[i]
      if (triggerEventId != null && seg.event.id === triggerEventId) {
        hasTrigger = true
      }
      ticks.push(seg)
    }
    if (triggerEventId != null && !hasTrigger) {
      const triggerSeg = segments.find((seg) => seg.event.id === triggerEventId)
      if (triggerSeg) ticks.push(triggerSeg)
    }
    return ticks
  }, [timeline, triggerEventId])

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
            {scrubberTicks.map((segment) => {
              const isTrigger =
                triggerEventId != null && segment.event.id === triggerEventId
              return (
                <span
                  key={segment.event.id}
                  className={
                    isTrigger
                      ? "absolute -top-0.5 h-2.5 w-[3px] -translate-x-1/2 rounded-full ring-1 ring-background"
                      : "absolute top-0 h-1.5 w-[2px] -translate-x-1/2 rounded-full"
                  }
                  style={{
                    left: `${(segment.startTimeMs / maxMs) * 100}%`,
                    backgroundColor: segment.isCut
                      ? "var(--foreground)"
                      : (colorByTeam[segment.event.team] ??
                        "var(--muted-foreground)"),
                  }}
                />
              )
            })}
          </div>
        )}
      </div>

      {showPlayerControls && playerOptions && onPlayerOptionsChange && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-0.5 text-xs text-muted-foreground">
          <div className="flex items-center gap-1.5">
            <Checkbox
              id="playback-360-players"
              checked={playerOptions.showPlayers}
              onCheckedChange={(checked) =>
                onPlayerOptionsChange({
                  ...playerOptions,
                  showPlayers: checked === true,
                })
              }
            />
            <Label
              htmlFor="playback-360-players"
              className="cursor-pointer text-xs font-medium text-foreground"
            >
              {has360Frames ? "360 Players" : "Shot players"}
            </Label>
          </div>
          {has360Frames && playerOptions.showPlayers && (
            <>
              <div className="flex items-center gap-1.5">
                <Checkbox
                  id="playback-360-cone"
                  checked={playerOptions.showCameraCone}
                  onCheckedChange={(checked) =>
                    onPlayerOptionsChange({
                      ...playerOptions,
                      showCameraCone: checked === true,
                    })
                  }
                />
                <Label
                  htmlFor="playback-360-cone"
                  className="cursor-pointer text-xs font-normal"
                >
                  Camera cone
                </Label>
              </div>
              <div className="flex items-center gap-1.5">
                <Checkbox
                  id="playback-360-tails"
                  checked={playerOptions.showMotionTails}
                  onCheckedChange={(checked) =>
                    onPlayerOptionsChange({
                      ...playerOptions,
                      showMotionTails: checked === true,
                    })
                  }
                />
                <Label
                  htmlFor="playback-360-tails"
                  className="cursor-pointer text-xs font-normal"
                >
                  Motion tails
                </Label>
              </div>
              <div className="flex items-center gap-1.5">
                <Checkbox
                  id="playback-360-interpolate"
                  checked={playerOptions.interpolateMotion}
                  onCheckedChange={(checked) =>
                    onPlayerOptionsChange({
                      ...playerOptions,
                      interpolateMotion: checked === true,
                    })
                  }
                />
                <Label
                  htmlFor="playback-360-interpolate"
                  className="cursor-pointer text-xs font-normal"
                >
                  Interpolate
                </Label>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
