import type { EventPublic } from "@/client"
import {
  type ExportFormat,
  estimateExportFrameCount,
} from "@/lib/gifDeltaEncoder"
import {
  type BallTimeline,
  sampleTimelineAt,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import {
  computeExportLayout,
  drawExportBackdropChrome,
  drawExportBottomCaption,
  type ExportChromeOptions,
  type ExportFramingPreset,
} from "@/lib/pitchExportChrome"
import {
  buildExportFilename,
  type ExportThemeMode,
  type ResolvedPitchPalette,
} from "@/lib/pitchPalette"
import {
  buildPlayerTimelineModel,
  type Player360Options,
  type PlayerTimelineModel,
} from "@/lib/pitchPlayers360"
import {
  createPitchBackdropCache,
  drawAnimatedScene,
  drawStaticScene,
} from "@/lib/pitchSceneRenderer"
import type {
  WorkerInboundMessage,
  WorkerOutboundMessage,
} from "@/workers/mediaExport.worker"

export interface Mp4Capability {
  supported: boolean
  codec: string | null
  reason?: string
}

export interface MediaExportResult {
  blob: Blob
  url: string
  filename: string
  format: ExportFormat
  frameCount: number
  byteLength: number
}

export interface MediaExportHandle {
  promise: Promise<MediaExportResult>
  cancel: () => void
}

export interface StaticPngExportOptions {
  width: number
  height: number
  framing: ExportFramingPreset
  palette: ResolvedPitchPalette
  title: string
  sequenceLabel: string
  homeTeam: string
  awayTeam: string
  mirroredTeam: string | null
  showRails: boolean
  showCaptionBar: boolean
  events?: EventPublic[]
  selectedEventId?: string | null
  timeline?: BallTimeline
  sampleTimeMs?: number
  trailStyle?: TrailStyle
  playerModel?: PlayerTimelineModel | null
  playerOptions?: Player360Options
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
  captionFallbackText?: string
}

export interface AnimatedExportSettings {
  format: "mp4" | "gif"
  speed: 0.5 | 1 | 1.5 | 2
  width: number
  height: number
  fps: 15 | 20 | 30
  trailStyle: TrailStyle
  theme: ExportThemeMode
  framing: ExportFramingPreset
  showRails: boolean
  showCaptionBar: boolean
  codec?: string | null
}

export interface AnimatedExportContext {
  title: string
  sequenceLabel: string
  homeTeam: string
  awayTeam: string
  palette: ResolvedPitchPalette
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
  playerOptions?: Player360Options
}

const AVC_CANDIDATE_CODECS = [
  "avc1.640028",
  "avc1.4d0028",
  "avc1.420028",
  "avc1.64001f",
  "avc1.4d001f",
  "avc1.42001f",
]
const DEFAULT_VIDEO_BITRATE = 2_500_000
const STATIC_PNG_PIXEL_RATIO = 2

export function snapEven(value: number): number {
  if (!Number.isFinite(value)) return 2
  const rounded = Math.floor(value)
  const even = rounded - (rounded % 2)
  return Math.max(2, even)
}

export async function detectMp4EncodeSupport(
  width = 800,
  height = 580,
  fps = 15,
): Promise<Mp4Capability> {
  if (
    typeof globalThis.VideoEncoder === "undefined" ||
    typeof globalThis.VideoEncoder.isConfigSupported !== "function"
  ) {
    return {
      supported: false,
      codec: null,
      reason: "WebCodecs VideoEncoder unavailable",
    }
  }

  const encodedWidth = snapEven(width)
  const encodedHeight = snapEven(height)
  let lastReason = "H.264 encoding not supported"

  for (const codec of AVC_CANDIDATE_CODECS) {
    try {
      const support = await globalThis.VideoEncoder.isConfigSupported({
        codec,
        width: encodedWidth,
        height: encodedHeight,
        bitrate: DEFAULT_VIDEO_BITRATE,
        framerate: fps,
      })
      if (support?.supported) {
        return { supported: true, codec }
      }
    } catch (error) {
      lastReason = error instanceof Error ? error.message : String(error)
    }
  }

  return {
    supported: false,
    codec: null,
    reason: lastReason,
  }
}

export function canCopyImageToClipboard(): boolean {
  return (
    typeof navigator !== "undefined" &&
    Boolean(navigator.clipboard) &&
    typeof navigator.clipboard.write === "function" &&
    typeof globalThis.ClipboardItem !== "undefined"
  )
}

export async function copyPngBlobToClipboard(blob: Blob): Promise<boolean> {
  if (!canCopyImageToClipboard()) {
    return false
  }
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })])
    return true
  } catch {
    return false
  }
}

function resolveStaticCaptionEvent(
  events: EventPublic[],
  selectedEventId?: string | null,
): EventPublic | null {
  if (selectedEventId != null) {
    const selected = events.find((event) => event.id === selectedEventId)
    if (selected) return selected
  }
  for (let i = events.length - 1; i >= 0; i -= 1) {
    const event = events[i]
    if (event.location_x != null && event.location_y != null) {
      return event
    }
  }
  return null
}

function canvasToPngBlob(canvas: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) {
        resolve(blob)
      } else {
        reject(new Error("Failed to encode PNG blob"))
      }
    }, "image/png")
  })
}

function buildChromeOptions(
  preset: ExportFramingPreset,
  showRails: boolean,
  showCaptionBar: boolean,
  context: Pick<
    AnimatedExportContext,
    | "palette"
    | "title"
    | "sequenceLabel"
    | "homeTeam"
    | "awayTeam"
    | "jerseyByPlayerId"
    | "jerseyByPlayerName"
    | "displayNameByPlayerId"
    | "displayNameByPlayerName"
  >,
): ExportChromeOptions {
  return {
    preset,
    palette: context.palette,
    title: context.title,
    sequenceLabel: context.sequenceLabel,
    homeTeam: context.homeTeam,
    awayTeam: context.awayTeam,
    showRails,
    showCaptionBar,
    jerseyByPlayerId: context.jerseyByPlayerId,
    jerseyByPlayerName: context.jerseyByPlayerName,
    displayNameByPlayerId: context.displayNameByPlayerId,
    displayNameByPlayerName: context.displayNameByPlayerName,
  }
}

export async function exportStaticPng(
  options: StaticPngExportOptions,
): Promise<MediaExportResult> {
  if (typeof document !== "undefined" && document.fonts?.ready) {
    await document.fonts.ready
  }

  const canvas = document.createElement("canvas")
  canvas.width = options.width * STATIC_PNG_PIXEL_RATIO
  canvas.height = options.height * STATIC_PNG_PIXEL_RATIO

  const ctx = canvas.getContext("2d")
  if (!ctx) {
    throw new Error("Failed to acquire 2D canvas context for PNG export")
  }
  ctx.scale(STATIC_PNG_PIXEL_RATIO, STATIC_PNG_PIXEL_RATIO)

  const chromeOptions = buildChromeOptions(
    options.framing,
    options.showRails,
    options.showCaptionBar,
    options,
  )

  const layout = computeExportLayout(options.width, options.height, {
    preset: options.framing,
    showRails: options.showRails,
    showCaptionBar: options.showCaptionBar,
  })

  drawExportBackdropChrome(ctx, layout, chromeOptions)

  const backdropCache = createPitchBackdropCache()
  const animatedSample =
    options.timeline && options.timeline.segments.length > 0
      ? sampleTimelineAt(options.timeline, options.sampleTimeMs ?? 0)
      : null

  if (options.timeline && animatedSample) {
    drawAnimatedScene(
      ctx,
      layout.pitchViewport,
      options.timeline,
      animatedSample,
      {
        palette: options.palette,
        homeTeam: options.homeTeam,
        trailStyle: options.trailStyle ?? "fading",
        displayNameByPlayerId: options.displayNameByPlayerId,
        displayNameByPlayerName: options.displayNameByPlayerName,
        playerModel: options.playerModel ?? null,
        playerOptions: options.playerOptions,
        backdropCache,
      },
    )
    drawExportBottomCaption(
      ctx,
      layout,
      animatedSample.segment.event,
      chromeOptions,
      options.captionFallbackText,
    )
  } else {
    const events = options.events ?? []
    drawStaticScene(ctx, layout.pitchViewport, events, {
      palette: options.palette,
      homeTeam: options.homeTeam,
      awayTeam: options.awayTeam,
      mirroredTeam: options.mirroredTeam,
      selectedEventId: options.selectedEventId,
      backdropCache,
    })
    drawExportBottomCaption(
      ctx,
      layout,
      resolveStaticCaptionEvent(events, options.selectedEventId),
      chromeOptions,
      options.captionFallbackText,
    )
  }

  const blob = await canvasToPngBlob(canvas)
  const filename = buildExportFilename(
    options.homeTeam,
    options.awayTeam,
    options.sequenceLabel,
    "png",
  )

  return {
    blob,
    url: URL.createObjectURL(blob),
    filename,
    format: "png",
    frameCount: 1,
    byteLength: blob.size,
  }
}

function createAbortError(): DOMException {
  return new DOMException("Export cancelled", "AbortError")
}

function createExportWorker(): Worker {
  return new Worker(
    new URL("../workers/mediaExport.worker.ts", import.meta.url),
    { type: "module" },
  )
}

function yieldToMainThread(): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, 0)
  })
}

export function startAnimatedExport(
  timeline: BallTimeline,
  settings: AnimatedExportSettings,
  context: AnimatedExportContext,
  onProgress: (done: number, total: number) => void,
): MediaExportHandle {
  const totalFrames = estimateExportFrameCount(
    timeline.totalDurationMs,
    settings.speed,
    settings.fps,
  )
  const renderWidth =
    settings.format === "mp4" ? snapEven(settings.width) : settings.width
  const renderHeight =
    settings.format === "mp4" ? snapEven(settings.height) : settings.height

  const worker = createExportWorker()
  let settled = false
  let cancelled = false
  let rejectPromise: ((reason?: unknown) => void) | null = null

  const cleanup = () => {
    worker.terminate()
  }

  const promise = new Promise<MediaExportResult>((resolve, reject) => {
    rejectPromise = reject

    const fail = (error: unknown) => {
      if (settled) return
      settled = true
      cleanup()
      reject(error)
    }

    worker.onmessage = (event: MessageEvent<WorkerOutboundMessage>) => {
      if (settled) return
      const data = event.data
      if (data.type === "progress") {
        onProgress(data.done, data.total)
        return
      }
      if (data.type === "done") {
        settled = true
        cleanup()
        const blob = new Blob([data.buffer], { type: data.mimeType })
        const filename = buildExportFilename(
          context.homeTeam,
          context.awayTeam,
          context.sequenceLabel,
          settings.format,
        )
        resolve({
          blob,
          url: URL.createObjectURL(blob),
          filename,
          format: settings.format,
          frameCount: data.frameCount,
          byteLength: blob.size,
        })
        return
      }
      fail(new Error(data.message))
    }

    worker.onerror = (event: ErrorEvent) => {
      fail(new Error(event.message || "Export worker failed"))
    }

    if (typeof globalThis.OffscreenCanvas !== "undefined") {
      const message: WorkerInboundMessage = {
        type: "render-offscreen",
        format: settings.format,
        width: renderWidth,
        height: renderHeight,
        fps: settings.fps,
        totalFrames,
        speed: settings.speed,
        trailStyle: settings.trailStyle,
        framing: settings.framing,
        showRails: settings.showRails,
        showCaptionBar: settings.showCaptionBar,
        codec: settings.codec,
        timeline,
        context,
      }
      worker.postMessage(message)
      return
    }

    const runMainThreadFallback = async () => {
      if (totalFrames <= 0 || timeline.segments.length === 0) {
        fail(new Error("No plottable events to export"))
        return
      }

      const canvas = document.createElement("canvas")
      canvas.width = renderWidth
      canvas.height = renderHeight
      const ctx = canvas.getContext("2d", { willReadFrequently: true })
      if (!ctx) {
        fail(new Error("Failed to acquire 2D canvas context"))
        return
      }

      const chromeCanvas = document.createElement("canvas")
      chromeCanvas.width = renderWidth
      chromeCanvas.height = renderHeight
      const chromeCtx = chromeCanvas.getContext("2d")
      if (!chromeCtx) {
        fail(new Error("Failed to acquire chrome 2D canvas context"))
        return
      }

      const chromeOptions = buildChromeOptions(
        settings.framing,
        settings.showRails,
        settings.showCaptionBar,
        context,
      )

      const layout = computeExportLayout(renderWidth, renderHeight, {
        preset: settings.framing,
        showRails: settings.showRails,
        showCaptionBar: settings.showCaptionBar,
      })
      drawExportBackdropChrome(chromeCtx, layout, chromeOptions)

      const backdropCache = createPitchBackdropCache()
      const playerModel = context.playerOptions?.showPlayers
        ? buildPlayerTimelineModel(
            timeline,
            context.homeTeam,
            context.jerseyByPlayerId,
            context.jerseyByPlayerName,
          )
        : null

      const renderFrameToBuffer = (progress: number): ArrayBuffer => {
        const sampleTimeMs = progress * timeline.totalDurationMs
        const sample = sampleTimelineAt(timeline, sampleTimeMs)
        ctx.drawImage(chromeCanvas, 0, 0)
        if (sample) {
          drawAnimatedScene(ctx, layout.pitchViewport, timeline, sample, {
            palette: context.palette,
            homeTeam: context.homeTeam,
            trailStyle: settings.trailStyle,
            displayNameByPlayerId: context.displayNameByPlayerId,
            displayNameByPlayerName: context.displayNameByPlayerName,
            playerModel,
            playerOptions: context.playerOptions,
            backdropCache,
          })
          drawExportBottomCaption(
            ctx,
            layout,
            sample.segment.event,
            chromeOptions,
          )
        }
        const rgba = ctx.getImageData(0, 0, renderWidth, renderHeight).data
        return rgba.byteOffset === 0 &&
          rgba.byteLength === rgba.buffer.byteLength
          ? (rgba.buffer as ArrayBuffer)
          : rgba.slice().buffer
      }

      const sampleFrames: ArrayBuffer[] | undefined =
        settings.format === "gif"
          ? [0, 0.5, 1.0].map((t) => renderFrameToBuffer(t))
          : undefined

      if (cancelled || settled) return

      const initMessage: WorkerInboundMessage = {
        type: "init-stream",
        format: settings.format,
        width: renderWidth,
        height: renderHeight,
        fps: settings.fps,
        totalFrames,
        codec: settings.codec,
        sampleFrames,
      }
      worker.postMessage(initMessage, sampleFrames ?? [])

      for (let i = 0; i < totalFrames; i += 1) {
        if (cancelled || settled) return
        const t = totalFrames > 1 ? i / (totalFrames - 1) : 0
        const buffer = renderFrameToBuffer(t)
        const pushMessage: WorkerInboundMessage = {
          type: "push-frame",
          index: i,
          buffer,
        }
        worker.postMessage(pushMessage, [buffer])
        await yieldToMainThread()
      }

      if (cancelled || settled) return
      const finishMessage: WorkerInboundMessage = { type: "finish-stream" }
      worker.postMessage(finishMessage)
    }

    runMainThreadFallback().catch(fail)
  })

  return {
    promise,
    cancel: () => {
      if (settled || cancelled) return
      cancelled = true
      settled = true
      cleanup()
      rejectPromise?.(createAbortError())
    },
  }
}
