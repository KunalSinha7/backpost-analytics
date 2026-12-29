import { AlertCircle, Check, Copy, Download, Loader2 } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import type { EventPublic } from "@/client"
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
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
  type ExportFormat,
  estimateExportFrameCount,
  GIF_MAX_FRAMES,
  GIF_WARN_FRAMES,
  getExportGuardrailStatus,
  MP4_MAX_FRAMES,
  MP4_WARN_FRAMES,
} from "@/lib/gifDeltaEncoder"
import {
  canCopyImageToClipboard,
  copyPngBlobToClipboard,
  detectMp4EncodeSupport,
  exportStaticPng,
  type MediaExportHandle,
  type MediaExportResult,
  type Mp4Capability,
  snapEven,
  startAnimatedExport,
} from "@/lib/mediaExport"
import {
  type BallTimeline,
  formatEventClock,
  sampleTimelineAt,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import type { ExportFramingPreset } from "@/lib/pitchExportChrome"
import { type ExportThemeMode, resolveExportPalette } from "@/lib/pitchPalette"
import {
  buildPlayerTimelineModel,
  DEFAULT_PLAYER_360_OPTIONS,
  type Player360Options,
  type PlayerTimelineModel,
} from "@/lib/pitchPlayers360"

export interface ExportDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  mode: "static" | "animate"
  events: EventPublic[]
  selectedEventId: string | null
  mirroredTeam: string | null
  timeline: BallTimeline
  currentTimeMs: number
  defaultSpeed: 0.5 | 1 | 1.5 | 2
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
  {
    value: "640x460",
    label: "640 × 460 (Compact)",
    width: snapEven(640),
    height: snapEven(460),
  },
  {
    value: "800x580",
    label: "800 × 580 (Recommended)",
    width: snapEven(800),
    height: snapEven(580),
  },
  {
    value: "1000x724",
    label: "1000 × 724 (High detail)",
    width: snapEven(1000),
    height: snapEven(724),
  },
  {
    value: "1280x920",
    label: "1280 × 920 (HD)",
    width: snapEven(1280),
    height: snapEven(920),
  },
] as const

type ResolutionValue = (typeof RESOLUTIONS)[number]["value"]
type ExportFps = 15 | 20 | 30

function formatBytes(byteLength: number): string {
  if (byteLength >= 1024 * 1024) {
    return `${(byteLength / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${Math.max(1, Math.round(byteLength / 1024))} KB`
}

function getDefaultFpsForFormat(
  format: ExportFormat,
  currentFps: ExportFps,
): ExportFps {
  if (format === "gif") {
    return currentFps === 20 ? 20 : 15
  }
  if (format === "mp4") {
    return currentFps === 20 ? 20 : 30
  }
  return currentFps
}

export function ExportDialog({
  open,
  onOpenChange,
  mode,
  events,
  selectedEventId,
  mirroredTeam,
  timeline,
  currentTimeMs,
  defaultSpeed,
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
}: ExportDialogProps) {
  const [format, setFormat] = useState<ExportFormat>(
    mode === "static" ? "png" : "mp4",
  )
  const [mp4Support, setMp4Support] = useState<Mp4Capability | null>(null)
  const [framing, setFraming] = useState<ExportFramingPreset>("plate")
  const [speed, setSpeed] = useState<0.5 | 1 | 1.5 | 2>(defaultSpeed)
  const [resolution, setResolution] = useState<ResolutionValue>("800x580")
  const [fps, setFps] = useState<ExportFps>(30)
  const [trailStyle, setTrailStyle] = useState<TrailStyle>(defaultTrailStyle)
  const [theme, setTheme] = useState<ExportThemeMode>("match")
  const [showRails, setShowRails] = useState(true)
  const [showCaptionBar, setShowCaptionBar] = useState(true)
  const [playerOptions, setPlayerOptions] =
    useState<Player360Options>(defaultPlayerOptions)

  const [isExporting, setIsExporting] = useState(false)
  const [progress, setProgress] = useState({ done: 0, total: 0 })
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [result, setResult] = useState<MediaExportResult | null>(null)
  const [copied, setCopied] = useState(false)

  const exportHandleRef = useRef<MediaExportHandle | null>(null)
  const resultUrlRef = useRef<string | null>(null)
  const exportRunIdRef = useRef(0)
  const userPickedFormatRef = useRef(false)
  const wasOpenRef = useRef(false)
  const mp4SupportRef = useRef<Mp4Capability | null>(null)
  const copyTimerRef = useRef<number | null>(null)

  const selectedRes =
    RESOLUTIONS.find((item) => item.value === resolution) ?? RESOLUTIONS[1]
  const mp4Fps: ExportFps = fps === 20 ? 20 : 30

  const cleanupExport = useCallback(() => {
    exportRunIdRef.current += 1
    exportHandleRef.current?.cancel()
    exportHandleRef.current = null
    if (resultUrlRef.current) {
      URL.revokeObjectURL(resultUrlRef.current)
      resultUrlRef.current = null
    }
    if (copyTimerRef.current != null) {
      window.clearTimeout(copyTimerRef.current)
      copyTimerRef.current = null
    }
    setIsExporting(false)
    setProgress({ done: 0, total: 0 })
    setCopied(false)
  }, [])

  useEffect(() => {
    if (!open) {
      if (!wasOpenRef.current) return
      wasOpenRef.current = false
      cleanupExport()
      setResult(null)
      setErrorMessage(null)
      userPickedFormatRef.current = false
      return
    }

    if (wasOpenRef.current) return
    wasOpenRef.current = true
    userPickedFormatRef.current = false
    setSpeed(defaultSpeed)
    setTrailStyle(defaultTrailStyle)
    setPlayerOptions(defaultPlayerOptions)
    setErrorMessage(null)
    setResult(null)
    setCopied(false)

    const initialFormat: ExportFormat =
      mode === "static"
        ? "png"
        : mp4SupportRef.current?.supported === false
          ? "gif"
          : "mp4"
    setFormat(initialFormat)
    setFps(initialFormat === "gif" ? 15 : 30)
  }, [
    open,
    mode,
    defaultSpeed,
    defaultTrailStyle,
    defaultPlayerOptions,
    cleanupExport,
  ])

  useEffect(() => {
    if (!open || mode !== "animate") return

    let cancelled = false
    detectMp4EncodeSupport(selectedRes.width, selectedRes.height, mp4Fps).then(
      (capability) => {
        if (cancelled) return
        mp4SupportRef.current = capability
        setMp4Support(capability)
        if (!capability.supported) {
          setFormat((prev) => {
            if (prev === "mp4" || !userPickedFormatRef.current) {
              setFps((currentFps) => getDefaultFpsForFormat("gif", currentFps))
              return "gif"
            }
            return prev
          })
        }
      },
    )

    return () => {
      cancelled = true
    }
  }, [open, mode, selectedRes.width, selectedRes.height, mp4Fps])

  useEffect(() => {
    return () => {
      cleanupExport()
    }
  }, [cleanupExport])

  const handleFormatChange = (nextValue: string) => {
    const nextFormat = nextValue as ExportFormat
    if (nextFormat === "mp4" && !mp4Support?.supported) return
    userPickedFormatRef.current = true
    cleanupExport()
    setResult(null)
    setErrorMessage(null)
    setFormat(nextFormat)
    setFps((prev) => getDefaultFpsForFormat(nextFormat, prev))
  }

  const estSeconds = useMemo(
    () => (timeline.totalDurationMs / 1000 / speed).toFixed(1),
    [timeline.totalDurationMs, speed],
  )
  const estFrames = useMemo(
    () => estimateExportFrameCount(timeline.totalDurationMs, speed, fps),
    [timeline.totalDurationMs, speed, fps],
  )
  const guardrail = getExportGuardrailStatus(format, estFrames)

  const plottableStaticCount = useMemo(
    () =>
      events.filter(
        (event) => event.location_x != null && event.location_y != null,
      ).length,
    [events],
  )

  const pausedSample = useMemo(
    () => sampleTimelineAt(timeline, currentTimeMs),
    [timeline, currentTimeMs],
  )

  const canExportCurrentFormat =
    format === "png"
      ? mode === "static"
        ? plottableStaticCount > 0
        : timeline.plottableCount > 0
      : timeline.plottableCount > 0 &&
        guardrail !== "blocked" &&
        (format !== "mp4" || Boolean(mp4Support?.supported))

  const handleGenerate = async () => {
    if (!canExportCurrentFormat) return

    cleanupExport()
    setResult(null)
    setErrorMessage(null)
    setIsExporting(true)

    const runId = exportRunIdRef.current
    const isDocumentDark = document.documentElement.classList.contains("dark")
    const palette = resolveExportPalette(theme, isDocumentDark)

    if (format === "png") {
      try {
        const exported = await exportStaticPng({
          width: selectedRes.width,
          height: selectedRes.height,
          framing,
          palette,
          title: matchTitle,
          sequenceLabel,
          homeTeam,
          awayTeam,
          mirroredTeam,
          showRails,
          showCaptionBar,
          ...(mode === "static"
            ? {
                events,
                selectedEventId,
              }
            : {
                timeline,
                sampleTimeMs: currentTimeMs,
                trailStyle,
                playerModel:
                  playerModel ??
                  (playerOptions.showPlayers &&
                  (has360Frames || hasShotFreezeFrames)
                    ? buildPlayerTimelineModel(
                        timeline,
                        homeTeam,
                        jerseyByPlayerId,
                        jerseyByPlayerName,
                      )
                    : null),
                playerOptions,
              }),
          jerseyByPlayerId,
          jerseyByPlayerName,
          displayNameByPlayerId,
          displayNameByPlayerName,
        })
        if (exportRunIdRef.current !== runId) {
          URL.revokeObjectURL(exported.url)
          return
        }
        resultUrlRef.current = exported.url
        setResult(exported)
      } catch (error) {
        if (exportRunIdRef.current === runId) {
          setErrorMessage(
            error instanceof Error
              ? error.message
              : "Failed to generate PNG image.",
          )
        }
      } finally {
        if (exportRunIdRef.current === runId) {
          setIsExporting(false)
        }
      }
      return
    }

    const handle = startAnimatedExport(
      timeline,
      {
        format,
        speed,
        width: selectedRes.width,
        height: selectedRes.height,
        fps,
        trailStyle,
        theme,
        framing,
        showRails,
        showCaptionBar,
        codec: format === "mp4" ? mp4Support?.codec : undefined,
      },
      {
        title: matchTitle,
        sequenceLabel,
        homeTeam,
        awayTeam,
        palette,
        jerseyByPlayerId,
        jerseyByPlayerName,
        displayNameByPlayerId,
        displayNameByPlayerName,
        playerOptions,
      },
      (done, total) => setProgress({ done, total }),
    )
    exportHandleRef.current = handle

    try {
      const exported = await handle.promise
      exportHandleRef.current = null
      if (exportRunIdRef.current !== runId) {
        URL.revokeObjectURL(exported.url)
        return
      }
      resultUrlRef.current = exported.url
      setResult(exported)
    } catch (error) {
      exportHandleRef.current = null
      if (
        exportRunIdRef.current === runId &&
        !(error instanceof DOMException && error.name === "AbortError")
      ) {
        setErrorMessage(
          error instanceof Error
            ? error.message
            : `Failed to generate ${format.toUpperCase()}.`,
        )
      }
    } finally {
      if (exportRunIdRef.current === runId) {
        setIsExporting(false)
      }
    }
  }

  const handleDownload = () => {
    if (!result) return
    const link = document.createElement("a")
    link.href = result.url
    link.download = result.filename
    link.click()
  }

  const handleCopyImage = async () => {
    if (result?.format !== "png") return
    const ok = await copyPngBlobToClipboard(result.blob)
    if (ok) {
      setCopied(true)
      if (copyTimerRef.current != null) {
        window.clearTimeout(copyTimerRef.current)
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopied(false)
      }, 2000)
    } else {
      setErrorMessage("Failed to copy image to clipboard.")
    }
  }

  const percent =
    progress.total > 0
      ? Math.min(100, Math.round((progress.done / progress.total) * 100))
      : 0

  const showAnimationTimingControls = format !== "png"
  const showTrailAndPlayerControls = mode === "animate" || format !== "png"
  const showClipboardButton =
    result?.format === "png" && canCopyImageToClipboard()

  const descriptionText =
    format === "png"
      ? mode === "static"
        ? `${sequenceLabel} · ${plottableStaticCount} ${plottableStaticCount === 1 ? "event" : "events"} · Static pitch`
        : `${sequenceLabel} · Paused frame at ${pausedSample ? formatEventClock(pausedSample.segment.event) : "0:00"}`
      : `${sequenceLabel} · ${timeline.plottableCount} ${timeline.plottableCount === 1 ? "event" : "events"} · ~${estSeconds}s (${estFrames} frames)`

  const generateLabel =
    format === "png"
      ? result
        ? "Regenerate PNG"
        : "Export PNG"
      : format === "gif"
        ? result
          ? "Regenerate GIF"
          : "Generate GIF"
        : result
          ? "Regenerate MP4"
          : "Generate MP4"

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[90vh] flex-col overflow-hidden sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Export media</DialogTitle>
          <DialogDescription className="tabular-nums">
            {descriptionText}
          </DialogDescription>
        </DialogHeader>

        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto py-1 pr-3 text-sm">
          {mode === "animate" ? (
            <div className="flex flex-col gap-1.5">
              <Tabs
                variant="segmented"
                value={format}
                onValueChange={handleFormatChange}
              >
                <TabsList aria-label="Export format">
                  <TabsTrigger value="mp4" disabled={!mp4Support?.supported}>
                    MP4 Video
                  </TabsTrigger>
                  <TabsTrigger value="gif">GIF</TabsTrigger>
                  <TabsTrigger value="png">Still PNG</TabsTrigger>
                </TabsList>
              </Tabs>
              {mp4Support && !mp4Support.supported && (
                <p className="text-xs text-muted-foreground">
                  MP4 Video unavailable ({mp4Support.reason ?? "unsupported"}) —
                  using GIF or Still PNG.
                </p>
              )}
            </div>
          ) : (
            <div className="flex items-center justify-between gap-2 rounded-sm border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
              <span>Exporting filtered static pitch as high-DPI PNG</span>
              <span className="font-mono font-medium text-foreground">PNG</span>
            </div>
          )}

          {guardrail === "blocked" && format === "gif" && (
            <div className="flex items-start gap-2 rounded-sm border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              <span>
                Estimated {estFrames} frames exceeds the {GIF_MAX_FRAMES}-frame
                GIF cap. Switch to <strong>MP4 Video</strong>, increase{" "}
                <strong>Speed</strong>, use <strong>15 fps</strong>, or narrow
                your selection.
              </span>
            </div>
          )}

          {guardrail === "warn" && format === "gif" && (
            <div className="flex items-start gap-2 rounded-sm border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <AlertCircle className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span>
                Large GIF ({estFrames} frames, over {GIF_WARN_FRAMES} frames).
                Consider <strong>15 fps</strong>, <strong>640 × 460</strong>, or{" "}
                <strong>MP4 Video</strong> for faster encoding.
              </span>
            </div>
          )}

          {guardrail === "blocked" && format === "mp4" && (
            <div className="flex items-start gap-2 rounded-sm border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              <span>
                Estimated {estFrames} frames exceeds the {MP4_MAX_FRAMES}-frame
                MP4 cap. Increase <strong>Speed</strong>, lower to{" "}
                <strong>20 fps</strong>, or narrow your selection.
              </span>
            </div>
          )}

          {guardrail === "warn" && format === "mp4" && (
            <div className="flex items-start gap-2 rounded-sm border border-border bg-muted px-3 py-2 text-xs text-foreground">
              <AlertCircle className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span>
                Long MP4 render ({estFrames} frames, over {MP4_WARN_FRAMES}{" "}
                frames). Consider <strong>20 fps</strong> or a higher{" "}
                <strong>Speed</strong>.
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
              <Label htmlFor="export-framing" className="text-xs">
                Framing
              </Label>
              <Select
                value={framing}
                onValueChange={(value) =>
                  setFraming(value as ExportFramingPreset)
                }
              >
                <SelectTrigger id="export-framing" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="plate">Pitch Plate</SelectItem>
                  <SelectItem value="social">Social Card</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="export-theme" className="text-xs">
                Theme
              </Label>
              <Select
                value={theme}
                onValueChange={(value) => setTheme(value as ExportThemeMode)}
              >
                <SelectTrigger id="export-theme" className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="match">Match current</SelectItem>
                  <SelectItem value="paper">Paper (Light)</SelectItem>
                  <SelectItem value="dark">Ink Dark</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="export-resolution" className="text-xs">
                Resolution
              </Label>
              <Select
                value={resolution}
                onValueChange={(value) =>
                  setResolution(value as ResolutionValue)
                }
              >
                <SelectTrigger id="export-resolution" className="h-8 text-xs">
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

            {showAnimationTimingControls && (
              <>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="export-speed" className="text-xs">
                    Speed
                  </Label>
                  <Select
                    value={String(speed)}
                    onValueChange={(value) =>
                      setSpeed(Number(value) as 0.5 | 1 | 1.5 | 2)
                    }
                  >
                    <SelectTrigger id="export-speed" className="h-8 text-xs">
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
                  <Label htmlFor="export-fps" className="text-xs">
                    Frame rate
                  </Label>
                  <Select
                    value={String(fps)}
                    onValueChange={(value) =>
                      setFps(Number(value) as ExportFps)
                    }
                  >
                    <SelectTrigger id="export-fps" className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {format === "gif" ? (
                        <>
                          <SelectItem value="15">
                            15 fps (Smaller file)
                          </SelectItem>
                          <SelectItem value="20">
                            20 fps (Smoother motion)
                          </SelectItem>
                        </>
                      ) : (
                        <>
                          <SelectItem value="20">
                            20 fps (Faster render)
                          </SelectItem>
                          <SelectItem value="30">
                            30 fps (Broadcast smooth)
                          </SelectItem>
                        </>
                      )}
                    </SelectContent>
                  </Select>
                </div>
              </>
            )}

            {showTrailAndPlayerControls && (
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="export-trail" className="text-xs">
                  Trail style
                </Label>
                <Select
                  value={trailStyle}
                  onValueChange={(value) => setTrailStyle(value as TrailStyle)}
                >
                  <SelectTrigger id="export-trail" className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="fading">Fading tail</SelectItem>
                    <SelectItem value="full">Full trail</SelectItem>
                    <SelectItem value="active">Active only</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            )}

            <fieldset className="flex flex-col gap-2">
              <legend className="text-xs font-medium">Baked-in layers</legend>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="export-layer-rails"
                  checked={showRails}
                  onCheckedChange={(checked) => setShowRails(checked === true)}
                />
                <Label
                  htmlFor="export-layer-rails"
                  className="text-xs font-normal"
                >
                  Top team rails
                </Label>
              </div>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="export-layer-caption"
                  checked={showCaptionBar}
                  onCheckedChange={(checked) =>
                    setShowCaptionBar(checked === true)
                  }
                />
                <Label
                  htmlFor="export-layer-caption"
                  className="text-xs font-normal"
                >
                  Bottom event caption
                </Label>
              </div>
              {showTrailAndPlayerControls &&
                (has360Frames || hasShotFreezeFrames) && (
                  <>
                    <div className="flex items-center gap-2 pt-1">
                      <Checkbox
                        id="export-layer-360-players"
                        checked={playerOptions.showPlayers}
                        onCheckedChange={(checked) =>
                          setPlayerOptions({
                            ...playerOptions,
                            showPlayers: checked === true,
                          })
                        }
                      />
                      <Label
                        htmlFor="export-layer-360-players"
                        className="text-xs font-normal"
                      >
                        {has360Frames ? "360 players" : "Shot players"}
                      </Label>
                    </div>
                    {has360Frames && playerOptions.showPlayers && (
                      <>
                        <div className="flex items-center gap-2 pl-5">
                          <Checkbox
                            id="export-layer-camera-cone"
                            checked={playerOptions.showCameraCone}
                            onCheckedChange={(checked) =>
                              setPlayerOptions({
                                ...playerOptions,
                                showCameraCone: checked === true,
                              })
                            }
                          />
                          <Label
                            htmlFor="export-layer-camera-cone"
                            className="text-xs font-normal"
                          >
                            Camera cone
                          </Label>
                        </div>
                        <div className="flex items-center gap-2 pl-5">
                          <Checkbox
                            id="export-layer-motion-tails"
                            checked={playerOptions.showMotionTails}
                            onCheckedChange={(checked) =>
                              setPlayerOptions({
                                ...playerOptions,
                                showMotionTails: checked === true,
                              })
                            }
                          />
                          <Label
                            htmlFor="export-layer-motion-tails"
                            className="text-xs font-normal"
                          >
                            Motion tails
                          </Label>
                        </div>
                        <div className="flex items-center gap-2 pl-5">
                          <Checkbox
                            id="export-layer-interpolate"
                            checked={playerOptions.interpolateMotion}
                            onCheckedChange={(checked) =>
                              setPlayerOptions({
                                ...playerOptions,
                                interpolateMotion: checked === true,
                              })
                            }
                          />
                          <Label
                            htmlFor="export-layer-interpolate"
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
                  {format === "png"
                    ? "Rendering PNG…"
                    : `Rendering frame ${progress.done} / ${progress.total || estFrames}…`}
                </span>
                {format !== "png" && (
                  <span className="font-mono text-muted-foreground tabular-nums">
                    {percent}%
                  </span>
                )}
              </div>
              {format !== "png" && (
                <div className="h-2 w-full overflow-hidden rounded-sm bg-muted">
                  <div
                    className="h-full bg-primary transition-[width] duration-75"
                    style={{ width: `${percent}%` }}
                  />
                </div>
              )}
            </div>
          )}

          {result && !isExporting && (
            <div className="space-y-2.5 border-t border-border pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-primary">
                  {result.format.toUpperCase()} preview ready
                </span>
                <span className="font-mono text-muted-foreground tabular-nums">
                  {resolution.replace("x", "×")}
                  {result.format !== "png"
                    ? ` · ${fps} fps · ${result.frameCount} frames`
                    : ""}
                  {` · ${formatBytes(result.byteLength)}`}
                </span>
              </div>
              <div className="overflow-hidden rounded-sm border border-input bg-muted/40">
                {result.format === "mp4" ? (
                  <video
                    key={result.url}
                    src={result.url}
                    controls
                    loop
                    autoPlay
                    muted
                    playsInline
                    className="mx-auto block max-h-[260px] w-auto object-contain"
                  />
                ) : (
                  <img
                    src={result.url}
                    alt={`${matchTitle} ${sequenceLabel} pitch export`}
                    className="mx-auto block max-h-[260px] w-auto object-contain"
                  />
                )}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="truncate font-mono text-muted-foreground">
                  {result.filename}
                </span>
                <div className="flex items-center gap-2">
                  {showClipboardButton && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="gap-1.5"
                      onClick={handleCopyImage}
                    >
                      {copied ? (
                        <Check className="size-3.5" />
                      ) : (
                        <Copy className="size-3.5" />
                      )}
                      {copied ? "Copied" : "Copy image"}
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="gap-1.5"
                    onClick={handleDownload}
                  >
                    <Download className="size-3.5" />
                    Download {result.format.toUpperCase()}
                  </Button>
                </div>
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
            disabled={isExporting || !canExportCurrentFormat}
            onClick={handleGenerate}
          >
            {generateLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
