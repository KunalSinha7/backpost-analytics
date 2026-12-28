import { applyPalette, GIFEncoder, quantize } from "gifenc"
import {
  type BallTimeline,
  sampleTimelineAt,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import {
  buildExportFilename,
  type ExportThemeMode,
  type GifFrameOptions,
  renderTimelineFrameToCanvas,
} from "@/lib/pitchCanvasRenderer"

export const GIF_WARN_EVENT_COUNT = 60
export const GIF_MAX_EVENT_COUNT = 150

export type ExportGuardrailStatus = "ok" | "warn" | "blocked"

export interface GifExportSettings {
  speed: 0.5 | 1 | 1.5 | 2
  width: 640 | 800 | 1000
  height: 460 | 580 | 724
  fps: 15 | 20
  trailStyle: TrailStyle
  theme: ExportThemeMode
  showHeader: boolean
  showRails: boolean
  showCaptionBar: boolean
}

export interface GifExportResult {
  blob: Blob
  url: string
  filename: string
  frameCount: number
  byteLength: number
}

export interface GifExportHandle {
  promise: Promise<GifExportResult>
  cancel: () => void
}

type WorkerOutputMessage =
  | { type: "progress"; done: number; total: number }
  | { type: "done"; buffer: ArrayBuffer }
  | { type: "error"; message: string }

export function getExportGuardrailStatus(
  plottableEventCount: number,
): ExportGuardrailStatus {
  if (plottableEventCount > GIF_MAX_EVENT_COUNT) return "blocked"
  if (plottableEventCount > GIF_WARN_EVENT_COUNT) return "warn"
  return "ok"
}

export function encodeFramesToGifBytes(
  frames: Uint8ClampedArray[],
  width: number,
  height: number,
  delayMs: number,
): Uint8Array {
  const encoder = GIFEncoder()
  for (const rgba of frames) {
    const palette = quantize(rgba, 256)
    const index = applyPalette(rgba, palette)
    encoder.writeFrame(index, width, height, {
      palette,
      delay: delayMs,
      repeat: 0,
    })
  }
  encoder.finish()
  return encoder.bytes()
}

export function estimateExportFrameCount(
  totalDurationMs: number,
  speed: number,
  fps: number,
): number {
  if (totalDurationMs <= 0) return 0
  return Math.max(8, Math.round((totalDurationMs / 1000 / speed) * fps))
}

export function startGifExport(
  timeline: BallTimeline,
  settings: GifExportSettings,
  frameOptions: Omit<GifFrameOptions, "width" | "height" | "trailStyle">,
  onProgress: (done: number, total: number) => void,
): GifExportHandle {
  let cancelled = false
  let activeWorker: Worker | null = null
  let rejectPromise: ((reason?: unknown) => void) | null = null

  const cancel = () => {
    if (cancelled) return
    cancelled = true
    if (activeWorker) {
      activeWorker.terminate()
      activeWorker = null
    }
    if (rejectPromise) {
      const reject = rejectPromise
      rejectPromise = null
      reject(new DOMException("GIF export cancelled", "AbortError"))
    }
  }

  const promise = new Promise<GifExportResult>((resolve, reject) => {
    rejectPromise = reject

    if (timeline.plottableCount === 0) {
      rejectPromise = null
      reject(new Error("No plottable events to export."))
      return
    }

    const totalFrames = estimateExportFrameCount(
      timeline.totalDurationMs,
      settings.speed,
      settings.fps,
    )
    const delayMs = Math.round(1000 / settings.fps)
    const canvas = document.createElement("canvas")
    canvas.width = settings.width
    canvas.height = settings.height
    const ctx = canvas.getContext("2d", { willReadFrequently: true })
    if (!ctx) {
      rejectPromise = null
      reject(new Error("Canvas 2D context is unavailable."))
      return
    }

    const fullOptions: GifFrameOptions = {
      ...frameOptions,
      width: settings.width,
      height: settings.height,
      trailStyle: settings.trailStyle,
    }

    const frameBuffers: ArrayBuffer[] = []
    for (let i = 0; i < totalFrames; i += 1) {
      if (cancelled) return
      const timeMs =
        totalFrames === 1
          ? 0
          : (i / (totalFrames - 1)) * timeline.totalDurationMs
      const sample = sampleTimelineAt(timeline, timeMs)
      if (!sample) continue
      renderTimelineFrameToCanvas(ctx, timeline, sample, fullOptions)
      const imageData = ctx.getImageData(0, 0, settings.width, settings.height)
      frameBuffers.push(imageData.data.buffer)
    }

    if (cancelled) return

    const worker = new Worker(
      new URL("../workers/gifEncoder.worker.ts", import.meta.url),
      { type: "module" },
    )
    activeWorker = worker

    worker.onmessage = (event: MessageEvent<WorkerOutputMessage>) => {
      if (cancelled) return
      const message = event.data
      if (message.type === "progress") {
        onProgress(message.done, message.total)
        return
      }
      if (message.type === "error") {
        activeWorker = null
        worker.terminate()
        rejectPromise = null
        reject(new Error(message.message))
        return
      }
      activeWorker = null
      worker.terminate()
      rejectPromise = null

      const blob = new Blob([message.buffer], { type: "image/gif" })
      const url = URL.createObjectURL(blob)
      const filename = buildExportFilename(
        frameOptions.homeTeam,
        frameOptions.awayTeam,
        frameOptions.sequenceLabel,
      )
      resolve({
        blob,
        url,
        filename,
        frameCount: frameBuffers.length,
        byteLength: blob.size,
      })
    }

    worker.onerror = (error) => {
      if (cancelled) return
      activeWorker = null
      worker.terminate()
      rejectPromise = null
      reject(new Error(error.message || "GIF encoder worker failed."))
    }

    worker.postMessage(
      {
        frames: frameBuffers,
        width: settings.width,
        height: settings.height,
        delayMs,
      },
      frameBuffers,
    )
  })

  return { promise, cancel }
}
