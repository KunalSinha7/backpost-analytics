import { AlertCircle, Download, Loader2 } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  estimateExportFrameCount,
  GIF_MAX_EVENT_COUNT,
  GIF_WARN_EVENT_COUNT,
  type GifExportHandle,
  type GifExportResult,
  getExportGuardrailStatus,
  startGifExport,
} from "@/lib/gifExport"
import type { BallTimeline, TrailStyle } from "@/lib/pitchAnimation"
import {
  type ExportThemeMode,
  resolveExportPalette,
} from "@/lib/pitchCanvasRenderer"
import {
  DEFAULT_PLAYER_360_OPTIONS,
  type Player360Options,
  type PlayerTimelineModel,
} from "@/lib/pitchPlayers360"

interface ExportGifDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  timeline: BallTimeline
  defaultTrailStyle: TrailStyle
  matchTitle: string
  homeTeam: string
  awayTeam: string
  sequenceLabel: string
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
  playerModel?: PlayerTimelineModel | null
  defaultPlayerOptions?: Player360Options
  has360Frames?: boolean
  hasShotFreezeFrames?: boolean
}

const RESOLUTIONS = [
  { value: "640x460", label: "640 × 460 (Compact)", width: 640, height: 460 },
  {
    value: "800x580",
    label: "800 × 580 (Recommended)",
    width: 800,
    height: 580,
  },
  {
    value: "1000x724",
    label: "1000 × 724 (High detail)",
    width: 1000,
    height: 724,
  },
] as const

type ResolutionValue = (typeof RESOLUTIONS)[number]["value"]

function formatBytes(byteLength: number): string {
  if (byteLength >= 1024 * 1024) {
    return `${(byteLength / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${Math.max(1, Math.round(byteLength / 1024))} KB`
}

export function ExportGifDialog({
  open,
  onOpenChange,
  timeline,
  defaultTrailStyle,
  matchTitle,
  homeTeam,
  awayTeam,
  sequenceLabel,
  jerseyByPlayerId,
  jerseyByPlayerName,
  displayNameByPlayerId,
  displayNameByPlayerName,
  playerModel = null,
  defaultPlayerOptions = DEFAULT_PLAYER_360_OPTIONS,
  has360Frames = false,
  hasShotFreezeFrames = false,
}: ExportGifDialogProps) {
  const [speed, setSpeed] = useState<0.5 | 1 | 1.5 | 2>(1)
  const [resolution, setResolution] = useState<ResolutionValue>("800x580")
  const [fps, setFps] = useState<15 | 20>(15)
  const [trailStyle, setTrailStyle] = useState<TrailStyle>(defaultTrailStyle)
  const [theme, setTheme] = useState<ExportThemeMode>("match")
  const [showRails, setShowRails] = useState(true)
  const [showCaptionBar, setShowCaptionBar] = useState(true)
  const [showHeader, setShowHeader] = useState(false)
  const [playerOptions, setPlayerOptions] =
    useState<Player360Options>(defaultPlayerOptions)

  const [isExporting, setIsExporting] = useState(false)
  const [progress, setProgress] = useState({ done: 0, total: 0 })
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [result, setResult] = useState<GifExportResult | null>(null)
  const exportHandleRef = useRef<GifExportHandle | null>(null)
  const resultUrlRef = useRef<string | null>(null)

  const cleanupExport = useCallback(() => {
    exportHandleRef.current?.cancel()
    exportHandleRef.current = null
    if (resultUrlRef.current) {
      URL.revokeObjectURL(resultUrlRef.current)
      resultUrlRef.current = null
    }
    setIsExporting(false)
    setProgress({ done: 0, total: 0 })
  }, [])

  useEffect(() => {
    if (open) {
      setTrailStyle(defaultTrailStyle)
      setPlayerOptions(defaultPlayerOptions)
      setErrorMessage(null)
    } else {
      cleanupExport()
      setResult(null)
      setErrorMessage(null)
    }
  }, [open, defaultTrailStyle, defaultPlayerOptions, cleanupExport])

  useEffect(() => {
    return () => {
      cleanupExport()
    }
  }, [cleanupExport])

  const guardrail = getExportGuardrailStatus(timeline.plottableCount)
  const estSeconds = useMemo(
    () => (timeline.totalDurationMs / 1000 / speed).toFixed(1),
    [timeline.totalDurationMs, speed],
  )
  const estFrames = useMemo(
    () => estimateExportFrameCount(timeline.totalDurationMs, speed, fps),
    [timeline.totalDurationMs, speed, fps],
  )

  const handleGenerate = async () => {
    if (guardrail === "blocked" || timeline.plottableCount === 0) return

    cleanupExport()
    setResult(null)
    setErrorMessage(null)
    setIsExporting(true)

    const selectedRes =
      RESOLUTIONS.find((item) => item.value === resolution) ?? RESOLUTIONS[1]
    const isDocumentDark = document.documentElement.classList.contains("dark")
    const palette = resolveExportPalette(theme, isDocumentDark)

    const handle = startGifExport(
      timeline,
      {
        speed,
        width: selectedRes.width,
        height: selectedRes.height,
        fps,
        trailStyle,
        theme,
        showHeader,
        showRails,
        showCaptionBar,
      },
      {
        showHeader,
        showRails,
        showCaptionBar,
        title: matchTitle,
        sequenceLabel,
        homeTeam,
        awayTeam,
        palette,
        jerseyByPlayerId,
        jerseyByPlayerName,
        displayNameByPlayerId,
        displayNameByPlayerName,
        playerModel,
        playerOptions,
      },
      (done, total) => setProgress({ done, total }),
    )
    exportHandleRef.current = handle

    try {
      const exported = await handle.promise
      exportHandleRef.current = null
      resultUrlRef.current = exported.url
      setResult(exported)
    } catch (error) {
      exportHandleRef.current = null
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        setErrorMessage(
          error instanceof Error ? error.message : "Failed to generate GIF.",
        )
      }
    } finally {
      setIsExporting(false)
    }
  }

  const handleDownload = () => {
    if (!result) return
    const link = document.createElement("a")
    link.href = result.url
    link.download = result.filename
    link.click()
  }

  const percent =
    progress.total > 0
      ? Math.min(100, Math.round((progress.done / progress.total) * 100))
      : 0

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[90vh] flex-col overflow-hidden sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Export GIF</DialogTitle>
          <DialogDescription className="tabular-nums">
            {sequenceLabel} · {timeline.plottableCount}{" "}
            {timeline.plottableCount === 1 ? "event" : "events"} · ~{estSeconds}
            s ({estFrames} frames)
          </DialogDescription>
        </DialogHeader>

        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto py-1 pr-3 text-sm">
          {guardrail === "blocked" && (
            <div className="flex items-start gap-2 rounded-sm border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              <span>
                Selection exceeds the {GIF_MAX_EVENT_COUNT}-event GIF export cap
                ({timeline.plottableCount} events). Narrow your filter with{" "}
                <strong>Possession chain</strong> or{" "}
                <strong>Index range</strong> before exporting.
              </span>
            </div>
          )}

          {guardrail === "warn" && (
            <div className="flex items-start gap-2 rounded-sm border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <AlertCircle className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span>
                Large selection (over {GIF_WARN_EVENT_COUNT} events). Encoding
                may take longer and produce a larger file — consider{" "}
                <strong>15 fps</strong> or <strong>640 × 460</strong>.
              </span>
            </div>
          )}

          {errorMessage && (
            <div className="rounded-sm border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {errorMessage}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="gif-speed" className="text-xs">
                Speed
              </Label>
              <Select
                value={String(speed)}
                onValueChange={(value) =>
                  setSpeed(Number(value) as 0.5 | 1 | 1.5 | 2)
                }
              >
                <SelectTrigger id="gif-speed" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="0.5">0.5× (Slow study)</SelectItem>
                  <SelectItem value="1">1× (Real-time feel)</SelectItem>
                  <SelectItem value="1.5">1.5×</SelectItem>
                  <SelectItem value="2">2× (Compact loop)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="gif-resolution" className="text-xs">
                Resolution
              </Label>
              <Select
                value={resolution}
                onValueChange={(value) =>
                  setResolution(value as ResolutionValue)
                }
              >
                <SelectTrigger id="gif-resolution" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {RESOLUTIONS.map((item) => (
                    <SelectItem key={item.value} value={item.value}>
                      {item.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="gif-fps" className="text-xs">
                Frame rate
              </Label>
              <Select
                value={String(fps)}
                onValueChange={(value) => setFps(Number(value) as 15 | 20)}
              >
                <SelectTrigger id="gif-fps" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="15">15 fps (Smaller file)</SelectItem>
                  <SelectItem value="20">20 fps (Smoother motion)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="gif-trail" className="text-xs">
                Trail style
              </Label>
              <Select
                value={trailStyle}
                onValueChange={(value) => setTrailStyle(value as TrailStyle)}
              >
                <SelectTrigger id="gif-trail" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="fading">Fading tail</SelectItem>
                  <SelectItem value="full">Full trail</SelectItem>
                  <SelectItem value="active">Active only</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="gif-theme" className="text-xs">
                Theme
              </Label>
              <Select
                value={theme}
                onValueChange={(value) => setTheme(value as ExportThemeMode)}
              >
                <SelectTrigger id="gif-theme" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="match">Match current</SelectItem>
                  <SelectItem value="paper">Paper (Light)</SelectItem>
                  <SelectItem value="dark">Ink Dark</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <fieldset className="flex flex-col gap-2">
              <legend className="text-xs font-medium">Baked-in layers</legend>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="gif-layer-rails"
                  checked={showRails}
                  onCheckedChange={(checked) => setShowRails(checked === true)}
                />
                <Label
                  htmlFor="gif-layer-rails"
                  className="text-xs font-normal"
                >
                  Top team rails
                </Label>
              </div>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="gif-layer-caption"
                  checked={showCaptionBar}
                  onCheckedChange={(checked) =>
                    setShowCaptionBar(checked === true)
                  }
                />
                <Label
                  htmlFor="gif-layer-caption"
                  className="text-xs font-normal"
                >
                  Bottom event caption
                </Label>
              </div>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="gif-layer-header"
                  checked={showHeader}
                  onCheckedChange={(checked) => setShowHeader(checked === true)}
                />
                <Label
                  htmlFor="gif-layer-header"
                  className="text-xs font-normal"
                >
                  Match title header
                </Label>
              </div>
              {(has360Frames || hasShotFreezeFrames) && (
                <>
                  <div className="flex items-center gap-2 pt-1">
                    <Checkbox
                      id="gif-layer-360-players"
                      checked={playerOptions.showPlayers}
                      onCheckedChange={(checked) =>
                        setPlayerOptions({
                          ...playerOptions,
                          showPlayers: checked === true,
                        })
                      }
                    />
                    <Label
                      htmlFor="gif-layer-360-players"
                      className="text-xs font-normal"
                    >
                      {has360Frames ? "360 players" : "Shot players"}
                    </Label>
                  </div>
                  {has360Frames && playerOptions.showPlayers && (
                    <>
                      <div className="flex items-center gap-2 pl-5">
                        <Checkbox
                          id="gif-layer-camera-cone"
                          checked={playerOptions.showCameraCone}
                          onCheckedChange={(checked) =>
                            setPlayerOptions({
                              ...playerOptions,
                              showCameraCone: checked === true,
                            })
                          }
                        />
                        <Label
                          htmlFor="gif-layer-camera-cone"
                          className="text-xs font-normal"
                        >
                          Camera cone
                        </Label>
                      </div>
                      <div className="flex items-center gap-2 pl-5">
                        <Checkbox
                          id="gif-layer-motion-tails"
                          checked={playerOptions.showMotionTails}
                          onCheckedChange={(checked) =>
                            setPlayerOptions({
                              ...playerOptions,
                              showMotionTails: checked === true,
                            })
                          }
                        />
                        <Label
                          htmlFor="gif-layer-motion-tails"
                          className="text-xs font-normal"
                        >
                          Motion tails
                        </Label>
                      </div>
                      <div className="flex items-center gap-2 pl-5">
                        <Checkbox
                          id="gif-layer-interpolate"
                          checked={playerOptions.interpolateMotion}
                          onCheckedChange={(checked) =>
                            setPlayerOptions({
                              ...playerOptions,
                              interpolateMotion: checked === true,
                            })
                          }
                        />
                        <Label
                          htmlFor="gif-layer-interpolate"
                          className="text-xs font-normal"
                        >
                          Interpolate motion
                        </Label>
                      </div>
                    </>
                  )}
                </>
              )}
            </fieldset>
          </div>

          {isExporting && (
            <div className="space-y-1.5 border-t border-border pt-3">
              <div className="flex items-center justify-between text-xs">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <Loader2 className="size-3.5 animate-spin" />
                  Rendering frame {progress.done} /{" "}
                  {progress.total || estFrames}…
                </span>
                <span className="font-mono text-muted-foreground tabular-nums">
                  {percent}%
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-sm bg-muted">
                <div
                  className="h-full bg-primary transition-[width] duration-75"
                  style={{ width: `${percent}%` }}
                />
              </div>
            </div>
          )}

          {result && !isExporting && (
            <div className="space-y-2.5 border-t border-border pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-primary">
                  GIF preview ready
                </span>
                <span className="font-mono text-muted-foreground tabular-nums">
                  {resolution.replace("x", "×")} · {fps} fps ·{" "}
                  {result.frameCount} frames · {formatBytes(result.byteLength)}
                </span>
              </div>
              <div className="overflow-hidden rounded-sm border border-input bg-muted/40">
                <img
                  src={result.url}
                  alt={`${matchTitle} ${sequenceLabel} animated pitch`}
                  className="mx-auto block max-h-[260px] w-auto object-contain"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="truncate font-mono text-muted-foreground">
                  {result.filename}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="gap-1.5"
                  onClick={handleDownload}
                >
                  <Download className="size-3.5" />
                  Download GIF
                </Button>
              </div>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
          >
            {isExporting ? "Cancel" : "Close"}
          </Button>
          <Button
            type="button"
            disabled={
              isExporting ||
              guardrail === "blocked" ||
              timeline.plottableCount === 0
            }
            onClick={handleGenerate}
          >
            {result ? "Regenerate GIF" : "Generate GIF"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
