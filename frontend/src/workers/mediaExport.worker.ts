import { ArrayBufferTarget, Muxer } from "mp4-muxer"
import {
  buildGlobalPalette,
  computeCentisecondDelays,
  createStreamingGifSession,
  type StreamingGifSession,
} from "@/lib/gifDeltaEncoder"
import type { BallTimeline, TrailStyle } from "@/lib/pitchAnimation"
import { sampleTimelineAt } from "@/lib/pitchAnimation"
import {
  computeExportLayout,
  drawExportBackdropChrome,
  drawExportBottomCaption,
  type ExportChromeOptions,
  type ExportFramingPreset,
} from "@/lib/pitchExportChrome"
import type { ResolvedPitchPalette } from "@/lib/pitchPalette"
import {
  buildPlayerTimelineModel,
  type Player360Options,
} from "@/lib/pitchPlayers360"
import {
  createPitchBackdropCache,
  drawAnimatedScene,
} from "@/lib/pitchSceneRenderer"

export interface WorkerExportContext {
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

export interface RenderOffscreenMessage {
  type: "render-offscreen"
  format: "mp4" | "gif"
  width: number
  height: number
  fps: number
  totalFrames: number
  speed: number
  trailStyle: TrailStyle
  framing: ExportFramingPreset
  showRails: boolean
  showCaptionBar: boolean
  codec?: string | null
  timeline: BallTimeline
  context: WorkerExportContext
}

export interface InitStreamMessage {
  type: "init-stream"
  format: "mp4" | "gif"
  width: number
  height: number
  fps: number
  totalFrames: number
  codec?: string | null
  sampleFrames?: ArrayBuffer[]
}

export interface PushFrameMessage {
  type: "push-frame"
  index: number
  buffer: ArrayBuffer
}

export interface FinishStreamMessage {
  type: "finish-stream"
}

export type WorkerInboundMessage =
  | RenderOffscreenMessage
  | InitStreamMessage
  | PushFrameMessage
  | FinishStreamMessage

export type WorkerOutboundMessage =
  | { type: "progress"; done: number; total: number }
  | {
      type: "done"
      buffer: ArrayBuffer
      mimeType: string
      frameCount: number
    }
  | { type: "error"; message: string }

interface WorkerScope {
  onmessage: ((event: MessageEvent<WorkerInboundMessage>) => void) | null
  postMessage: (
    message: WorkerOutboundMessage,
    transfer?: Transferable[],
  ) => void
}

const DEFAULT_AVC_CODECS = ["avc1.42001f", "avc1.4d001f", "avc1.64001f"]
const DEFAULT_VIDEO_BITRATE = 2_500_000

const scope = globalThis as unknown as WorkerScope

interface ActiveStreamState {
  format: "mp4" | "gif"
  width: number
  height: number
  fps: number
  totalFrames: number
  delays: number[]
  gifSession: StreamingGifSession | null
  muxer: Muxer<ArrayBufferTarget> | null
  encoder: VideoEncoder | null
  encoderError: Error | null
  emittedMp4Frames: number
}

let activeStream: ActiveStreamState | null = null

function snapEvenDimension(value: number): number {
  if (!Number.isFinite(value)) return 2
  const rounded = Math.floor(value)
  const even = rounded - (rounded % 2)
  return Math.max(2, even)
}

function ensureOwnedRgba(data: Uint8ClampedArray): Uint8ClampedArray {
  if (data.byteOffset === 0 && data.byteLength === data.buffer.byteLength) {
    return data
  }
  return data.slice()
}

function computeFrameTimestampUs(
  frameIndex: number,
  fps: number,
): { timestamp: number; duration: number } {
  const startUs = Math.round((frameIndex * 1_000_000) / fps)
  const endUs = Math.round(((frameIndex + 1) * 1_000_000) / fps)
  return { timestamp: startUs, duration: Math.max(1, endUs - startUs) }
}

async function resolveSupportedAvcCodec(
  preferred: string | null | undefined,
  width: number,
  height: number,
  fps: number,
): Promise<string> {
  if (typeof VideoEncoder === "undefined") {
    throw new Error("WebCodecs VideoEncoder is not available in worker")
  }
  const candidates = preferred
    ? [preferred, ...DEFAULT_AVC_CODECS.filter((c) => c !== preferred)]
    : DEFAULT_AVC_CODECS

  for (const codec of candidates) {
    try {
      const result = await VideoEncoder.isConfigSupported({
        codec,
        width,
        height,
        bitrate: DEFAULT_VIDEO_BITRATE,
        framerate: fps,
      })
      if (result.supported) {
        return codec
      }
    } catch {}
  }

  throw new Error("No supported H.264 codec found for MP4 export")
}

function createMp4Pipeline(
  width: number,
  height: number,
  fps: number,
  codec: string,
  onError: (err: Error) => void,
): { muxer: Muxer<ArrayBufferTarget>; encoder: VideoEncoder } {
  const target = new ArrayBufferTarget()
  const muxer = new Muxer({
    target,
    video: {
      codec: "avc",
      width,
      height,
      frameRate: fps,
    },
    fastStart: "in-memory",
  })

  const encoder = new VideoEncoder({
    output: (chunk, meta) => {
      muxer.addVideoChunk(chunk, meta)
    },
    error: (err) => {
      onError(err instanceof Error ? err : new Error(String(err)))
    },
  })

  encoder.configure({
    codec,
    width,
    height,
    bitrate: DEFAULT_VIDEO_BITRATE,
    framerate: fps,
  })

  return { muxer, encoder }
}

function postDoneBuffer(
  buffer: ArrayBuffer,
  mimeType: string,
  frameCount: number,
): void {
  scope.postMessage({ type: "done", buffer, mimeType, frameCount }, [buffer])
}

async function handleRenderOffscreen(
  message: RenderOffscreenMessage,
): Promise<void> {
  const { timeline, context, format, fps, totalFrames } = message
  if (totalFrames <= 0 || timeline.segments.length === 0) {
    throw new Error("No plottable events to export")
  }

  const width =
    format === "mp4" ? snapEvenDimension(message.width) : message.width
  const height =
    format === "mp4" ? snapEvenDimension(message.height) : message.height

  const canvas = new OffscreenCanvas(width, height)
  const ctx = canvas.getContext(
    "2d",
    format === "gif" ? { willReadFrequently: true } : undefined,
  )
  if (!ctx) {
    throw new Error("Failed to acquire OffscreenCanvas 2D context")
  }

  const chromeOptions: ExportChromeOptions = {
    preset: message.framing,
    palette: context.palette,
    title: context.title,
    sequenceLabel: context.sequenceLabel,
    homeTeam: context.homeTeam,
    awayTeam: context.awayTeam,
    showRails: message.showRails,
    showCaptionBar: message.showCaptionBar,
    jerseyByPlayerId: context.jerseyByPlayerId,
    jerseyByPlayerName: context.jerseyByPlayerName,
    displayNameByPlayerId: context.displayNameByPlayerId,
    displayNameByPlayerName: context.displayNameByPlayerName,
  }

  const layout = computeExportLayout(width, height, {
    preset: message.framing,
    showRails: message.showRails,
    showCaptionBar: message.showCaptionBar,
  })

  const chromeCanvas = new OffscreenCanvas(width, height)
  const chromeCtx = chromeCanvas.getContext("2d")
  if (!chromeCtx) {
    throw new Error("Failed to acquire chrome OffscreenCanvas 2D context")
  }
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

  const renderFrameAt = (progress: number): void => {
    const sampleTimeMs = progress * timeline.totalDurationMs
    const sample = sampleTimelineAt(timeline, sampleTimeMs)
    ctx.drawImage(chromeCanvas, 0, 0)
    if (!sample) return
    drawAnimatedScene(ctx, layout.pitchViewport, timeline, sample, {
      palette: context.palette,
      homeTeam: context.homeTeam,
      trailStyle: message.trailStyle,
      displayNameByPlayerId: context.displayNameByPlayerId,
      displayNameByPlayerName: context.displayNameByPlayerName,
      playerModel,
      playerOptions: context.playerOptions,
      backdropCache,
    })
    drawExportBottomCaption(ctx, layout, sample.segment.event, chromeOptions)
  }

  if (format === "gif") {
    const keyframeSamples: Uint8ClampedArray[] = []
    for (const t of [0, 0.5, 1.0]) {
      renderFrameAt(t)
      keyframeSamples.push(
        ensureOwnedRgba(ctx.getImageData(0, 0, width, height).data),
      )
    }

    const globalPalette = buildGlobalPalette(keyframeSamples)
    const delays = computeCentisecondDelays(totalFrames, fps)
    const session = createStreamingGifSession(width, height, globalPalette)

    for (let i = 0; i < totalFrames; i += 1) {
      const t = totalFrames > 1 ? i / (totalFrames - 1) : 0
      renderFrameAt(t)
      const rgba = ensureOwnedRgba(ctx.getImageData(0, 0, width, height).data)
      session.pushFrame(rgba, delays[i])
      scope.postMessage({ type: "progress", done: i + 1, total: totalFrames })
    }

    const bytes = session.finish()
    const transferBuffer = bytes.slice().buffer
    postDoneBuffer(transferBuffer, "image/gif", session.emittedFrameCount)
    return
  }

  const codec = await resolveSupportedAvcCodec(
    message.codec,
    width,
    height,
    fps,
  )
  let encoderError: Error | null = null
  const { muxer, encoder } = createMp4Pipeline(
    width,
    height,
    fps,
    codec,
    (err) => {
      encoderError = err
    },
  )

  const keyFrameInterval = Math.max(1, fps * 2)
  try {
    for (let i = 0; i < totalFrames; i += 1) {
      if (encoderError) {
        throw encoderError
      }
      const t = totalFrames > 1 ? i / (totalFrames - 1) : 0
      renderFrameAt(t)
      const { timestamp, duration } = computeFrameTimestampUs(i, fps)
      const videoFrame = new VideoFrame(canvas, { timestamp, duration })
      try {
        encoder.encode(videoFrame, { keyFrame: i % keyFrameInterval === 0 })
      } finally {
        videoFrame.close()
      }
      scope.postMessage({ type: "progress", done: i + 1, total: totalFrames })
    }

    await encoder.flush()
    if (encoderError) {
      throw encoderError
    }
    encoder.close()
    muxer.finalize()
    postDoneBuffer(muxer.target.buffer, "video/mp4", totalFrames)
  } catch (error) {
    try {
      encoder.close()
    } catch {}
    throw error
  }
}

async function handleInitStream(message: InitStreamMessage): Promise<void> {
  const { format, fps, totalFrames } = message
  const width =
    format === "mp4" ? snapEvenDimension(message.width) : message.width
  const height =
    format === "mp4" ? snapEvenDimension(message.height) : message.height

  if (format === "gif") {
    const sampleFrames = (message.sampleFrames ?? []).map(
      (buffer) => new Uint8ClampedArray(buffer),
    )
    const gifSession =
      sampleFrames.length > 0
        ? createStreamingGifSession(
            width,
            height,
            buildGlobalPalette(sampleFrames),
          )
        : null
    activeStream = {
      format,
      width,
      height,
      fps,
      totalFrames,
      delays: computeCentisecondDelays(totalFrames, fps),
      gifSession,
      muxer: null,
      encoder: null,
      encoderError: null,
      emittedMp4Frames: 0,
    }
    return
  }

  const codec = await resolveSupportedAvcCodec(
    message.codec,
    width,
    height,
    fps,
  )
  const state: ActiveStreamState = {
    format,
    width,
    height,
    fps,
    totalFrames,
    delays: [],
    gifSession: null,
    muxer: null,
    encoder: null,
    encoderError: null,
    emittedMp4Frames: 0,
  }
  const { muxer, encoder } = createMp4Pipeline(
    width,
    height,
    fps,
    codec,
    (err) => {
      state.encoderError = err
    },
  )
  state.muxer = muxer
  state.encoder = encoder
  activeStream = state
}

function handlePushFrame(message: PushFrameMessage): void {
  const state = activeStream
  if (!state) {
    throw new Error("Export stream not initialized")
  }

  if (state.format === "gif") {
    const rgba = new Uint8ClampedArray(message.buffer)
    if (!state.gifSession) {
      state.gifSession = createStreamingGifSession(
        state.width,
        state.height,
        buildGlobalPalette([rgba]),
      )
    }
    const delayMs = state.delays[message.index] ?? Math.round(1000 / state.fps)
    state.gifSession.pushFrame(rgba, delayMs)
    scope.postMessage({
      type: "progress",
      done: message.index + 1,
      total: state.totalFrames,
    })
    return
  }

  if (state.encoderError) {
    throw state.encoderError
  }
  if (!state.encoder) {
    throw new Error("MP4 encoder not initialized")
  }

  const { timestamp, duration } = computeFrameTimestampUs(
    message.index,
    state.fps,
  )
  const frameBytes = new Uint8Array(message.buffer)
  const videoFrame = new VideoFrame(frameBytes, {
    format: "RGBA",
    codedWidth: state.width,
    codedHeight: state.height,
    timestamp,
    duration,
  })
  const keyFrameInterval = Math.max(1, state.fps * 2)
  try {
    state.encoder.encode(videoFrame, {
      keyFrame: message.index % keyFrameInterval === 0,
    })
  } finally {
    videoFrame.close()
  }
  state.emittedMp4Frames += 1
  scope.postMessage({
    type: "progress",
    done: message.index + 1,
    total: state.totalFrames,
  })
}

async function handleFinishStream(): Promise<void> {
  const state = activeStream
  activeStream = null
  if (!state) {
    throw new Error("Export stream not initialized")
  }

  if (state.format === "gif") {
    if (!state.gifSession) {
      throw new Error("No frames pushed to GIF export stream")
    }
    const bytes = state.gifSession.finish()
    const transferBuffer = bytes.slice().buffer
    postDoneBuffer(
      transferBuffer,
      "image/gif",
      state.gifSession.emittedFrameCount,
    )
    return
  }

  if (!state.encoder || !state.muxer) {
    throw new Error("MP4 encoder not initialized")
  }
  await state.encoder.flush()
  if (state.encoderError) {
    state.encoder.close()
    throw state.encoderError
  }
  state.encoder.close()
  state.muxer.finalize()
  postDoneBuffer(state.muxer.target.buffer, "video/mp4", state.emittedMp4Frames)
}

let messageQueue: Promise<void> = Promise.resolve()

scope.onmessage = (event: MessageEvent<WorkerInboundMessage>) => {
  const message = event.data
  messageQueue = messageQueue.then(async () => {
    try {
      if (message.type === "render-offscreen") {
        await handleRenderOffscreen(message)
      } else if (message.type === "init-stream") {
        await handleInitStream(message)
      } else if (message.type === "push-frame") {
        handlePushFrame(message)
      } else {
        await handleFinishStream()
      }
    } catch (error: unknown) {
      if (activeStream?.encoder) {
        try {
          activeStream.encoder.close()
        } catch {}
      }
      activeStream = null
      const errMessage =
        error instanceof Error
          ? error.message
          : String(error ?? "Export failed")
      scope.postMessage({ type: "error", message: errMessage })
    }
  })
}
