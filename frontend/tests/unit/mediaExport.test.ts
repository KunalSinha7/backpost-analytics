import { afterEach, describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import {
  type AnimatedExportContext,
  type AnimatedExportSettings,
  canCopyImageToClipboard,
  copyPngBlobToClipboard,
  detectMp4EncodeSupport,
  exportStaticPng,
  snapEven,
  startAnimatedExport,
} from "../../src/lib/mediaExport"
import { buildBallTimeline } from "../../src/lib/pitchAnimation"
import { PAPER_PALETTE } from "../../src/lib/pitchPalette"
import type {
  WorkerInboundMessage,
  WorkerOutboundMessage,
} from "../../src/workers/mediaExport.worker"

const g = globalThis as Record<string, unknown>

const originalVideoEncoder = g.VideoEncoder
const originalVideoFrame = g.VideoFrame
const originalEncodedVideoChunk = g.EncodedVideoChunk
const originalWorker = g.Worker
const originalOffscreenCanvas = g.OffscreenCanvas
const originalClipboardItem = g.ClipboardItem
const originalDocument = g.document
const originalOnmessage = g.onmessage
const originalPostMessage = g.postMessage
const originalClipboardDescriptor = Object.getOwnPropertyDescriptor(
  navigator,
  "clipboard",
)
const originalCreateObjectURL = URL.createObjectURL

function restoreGlobals(): void {
  const restoreProp = (key: string, original: unknown) => {
    if (original === undefined) {
      delete g[key]
    } else {
      g[key] = original
    }
  }

  restoreProp("VideoEncoder", originalVideoEncoder)
  restoreProp("VideoFrame", originalVideoFrame)
  restoreProp("EncodedVideoChunk", originalEncodedVideoChunk)
  restoreProp("Worker", originalWorker)
  restoreProp("OffscreenCanvas", originalOffscreenCanvas)
  restoreProp("ClipboardItem", originalClipboardItem)
  restoreProp("document", originalDocument)
  restoreProp("onmessage", originalOnmessage)
  restoreProp("postMessage", originalPostMessage)

  if (originalClipboardDescriptor) {
    Object.defineProperty(navigator, "clipboard", originalClipboardDescriptor)
  } else {
    delete (navigator as unknown as Record<string, unknown>).clipboard
  }

  URL.createObjectURL = originalCreateObjectURL
}

function setNavigatorClipboard(value: unknown): void {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    writable: true,
    value,
  })
}

function createMock2dContext(width: number, height: number) {
  const scaleCalls: Array<[number, number]> = []
  let frameCounter = 0

  const noop = () => {}
  const ctx = {
    fillStyle: "",
    strokeStyle: "",
    lineWidth: 1,
    lineCap: "butt",
    lineJoin: "miter",
    globalAlpha: 1,
    font: "",
    textAlign: "left",
    textBaseline: "alphabetic",
    save: noop,
    restore: noop,
    translate: noop,
    rotate: noop,
    scale: (sx: number, sy: number) => {
      scaleCalls.push([sx, sy])
    },
    beginPath: noop,
    closePath: noop,
    moveTo: noop,
    lineTo: noop,
    quadraticCurveTo: noop,
    arc: noop,
    rect: noop,
    fill: noop,
    stroke: noop,
    fillRect: noop,
    strokeRect: noop,
    clearRect: noop,
    setLineDash: noop,
    fillText: noop,
    strokeText: noop,
    drawImage: noop,
    measureText: (text: string) => ({ width: text.length * 6 }),
    getImageData: (_x: number, _y: number, w: number, h: number) => {
      frameCounter += 1
      const data = new Uint8ClampedArray(w * h * 4)
      const val = (frameCounter * 37) % 255
      for (let i = 0; i < data.length; i += 4) {
        data[i] = val
        data[i + 1] = 80
        data[i + 2] = 60
        data[i + 3] = 255
      }
      return { width: w || width, height: h || height, data }
    },
  }

  return { ctx, scaleCalls }
}

function createMockOffscreenCanvasClass() {
  const instances: Array<{
    width: number
    height: number
    contextOptions: unknown
  }> = []

  class MockOffscreenCanvas {
    width: number
    height: number
    private mockCtx: ReturnType<typeof createMock2dContext> | null = null

    constructor(width: number, height: number) {
      this.width = width
      this.height = height
    }

    getContext(type: string, options?: unknown) {
      if (type !== "2d") return null
      if (!this.mockCtx) {
        this.mockCtx = createMock2dContext(this.width, this.height)
        instances.push({
          width: this.width,
          height: this.height,
          contextOptions: options,
        })
      }
      return this.mockCtx.ctx
    }
  }

  return { MockOffscreenCanvas, instances }
}

function makeSampleEvent(overrides: Partial<EventPublic> = {}): EventPublic {
  return {
    id: "evt-1",
    index: 1,
    period: 1,
    timestamp: "00:01:00.000",
    minute: 1,
    second: 0,
    type_name: "Pass",
    team: "Home FC",
    possession_team: "Home FC",
    player: "Alex Smith",
    player_id: "p1",
    pass_recipient: "Ben Jones",
    outcome: null,
    location_x: 30,
    location_y: 40,
    end_location_x: 52,
    end_location_y: 44,
    ball_location_x: 30,
    ball_location_y: 40,
    duration: 1.0,
    shot_statsbomb_xg: null,
    shot_end_location_x: null,
    shot_end_location_y: null,
    ...overrides,
  } as EventPublic
}

function makeTwoEventTimeline() {
  return buildBallTimeline(
    [
      makeSampleEvent({ id: "evt-1", index: 1 }),
      makeSampleEvent({
        id: "evt-2",
        index: 2,
        location_x: 52,
        location_y: 44,
        end_location_x: 74,
        end_location_y: 40,
        ball_location_x: 52,
        ball_location_y: 44,
      }),
    ],
    null,
  )
}

function makeContext(): AnimatedExportContext {
  return {
    title: "Home FC vs Away FC",
    sequenceLabel: "Events 1–2",
    homeTeam: "Home FC",
    awayTeam: "Away FC",
    palette: PAPER_PALETTE,
  }
}

function makeSettings(
  overrides: Partial<AnimatedExportSettings> = {},
): AnimatedExportSettings {
  return {
    format: "gif",
    speed: 1,
    width: 800,
    height: 580,
    fps: 15,
    trailStyle: "fading",
    theme: "paper",
    framing: "plate",
    showRails: true,
    showCaptionBar: true,
    ...overrides,
  }
}

afterEach(() => {
  restoreGlobals()
})

describe("snapEven", () => {
  test("rounds dimensions down to even integers with minimum 2", () => {
    expect(snapEven(801)).toBe(800)
    expect(snapEven(580)).toBe(580)
    expect(snapEven(1)).toBe(2)
    expect(snapEven(0)).toBe(2)
    expect(snapEven(-5)).toBe(2)
    expect(snapEven(Number.NaN)).toBe(2)
  })
})

describe("detectMp4EncodeSupport", () => {
  test("returns unsupported when VideoEncoder is undefined", async () => {
    delete g.VideoEncoder
    const result = await detectMp4EncodeSupport()
    expect(result.supported).toBe(false)
    expect(result.codec).toBeNull()
  })

  test("returns unsupported without throwing when isConfigSupported rejects", async () => {
    g.VideoEncoder = {
      isConfigSupported: async () => {
        throw new Error("codec probe failed")
      },
    }
    const result = await detectMp4EncodeSupport(800, 580, 15)
    expect(result.supported).toBe(false)
    expect(result.codec).toBeNull()
    expect(result.reason).toBe("codec probe failed")
  })

  test("returns unsupported when isConfigSupported reports false", async () => {
    g.VideoEncoder = {
      isConfigSupported: async () => ({ supported: false }),
    }
    const result = await detectMp4EncodeSupport(800, 580, 15)
    expect(result.supported).toBe(false)
    expect(result.codec).toBeNull()
  })

  test("returns supported with avc1.42001f when mocked as supported", async () => {
    g.VideoEncoder = {
      isConfigSupported: async (config: { codec: string }) => ({
        supported: config.codec === "avc1.42001f",
      }),
    }
    const result = await detectMp4EncodeSupport(800, 580, 15)
    expect(result).toEqual({ supported: true, codec: "avc1.42001f" })
  })

  test("continues probing fallback codecs if an earlier candidate rejects", async () => {
    g.VideoEncoder = {
      isConfigSupported: async (config: { codec: string }) => {
        if (config.codec === "avc1.42001f") {
          throw new Error("profile unsupported")
        }
        return { supported: config.codec === "avc1.4d001f" }
      },
    }
    const result = await detectMp4EncodeSupport(801, 581, 30)
    expect(result).toEqual({ supported: true, codec: "avc1.4d001f" })
  })

  test("selects a Level 4.0 codec for HD 1280x920 @ 30 fps when Level 3.1 is unsupported", async () => {
    const probedCodecs: string[] = []
    g.VideoEncoder = {
      isConfigSupported: async (config: {
        codec: string
        width: number
        height: number
        framerate: number
      }) => {
        probedCodecs.push(config.codec)
        expect(config.width).toBe(1280)
        expect(config.height).toBe(920)
        expect(config.framerate).toBe(30)
        const isLevel31 = config.codec.endsWith("1f")
        return { supported: !isLevel31 }
      },
    }
    const result = await detectMp4EncodeSupport(1280, 920, 30)
    expect(result.supported).toBe(true)
    expect(result.codec).toMatch(/^avc1\.(64|4d|42)0028$/)
    expect(probedCodecs[0]).toMatch(/28$/)
  })
})

describe("clipboard image export", () => {
  test("canCopyImageToClipboard returns false when navigator.clipboard is missing", () => {
    setNavigatorClipboard(undefined)
    g.ClipboardItem = class {}
    expect(canCopyImageToClipboard()).toBe(false)
  })

  test("canCopyImageToClipboard returns false when ClipboardItem is missing", () => {
    setNavigatorClipboard({ write: async () => {} })
    delete g.ClipboardItem
    expect(canCopyImageToClipboard()).toBe(false)
  })

  test("copyPngBlobToClipboard writes image/png ClipboardItem and handles failure", async () => {
    const writtenItems: unknown[] = []
    class MockClipboardItem {
      data: Record<string, Blob>
      constructor(data: Record<string, Blob>) {
        this.data = data
      }
    }
    g.ClipboardItem = MockClipboardItem
    setNavigatorClipboard({
      write: async (items: unknown[]) => {
        writtenItems.push(...items)
      },
    })

    const blob = new Blob([new Uint8Array([1, 2, 3])], { type: "image/png" })
    expect(await copyPngBlobToClipboard(blob)).toBe(true)
    expect(writtenItems).toHaveLength(1)
    expect((writtenItems[0] as MockClipboardItem).data["image/png"]).toBe(blob)

    setNavigatorClipboard({
      write: async () => {
        throw new Error("clipboard denied")
      },
    })
    expect(await copyPngBlobToClipboard(blob)).toBe(false)
  })
})

describe("exportStaticPng", () => {
  test("awaits document.fonts.ready, renders at 2x Retina scale, and returns MediaExportResult", async () => {
    let fontsResolved = false
    const createdCanvases: Array<{
      width: number
      height: number
      scaleCalls: Array<[number, number]>
    }> = []

    g.document = {
      fonts: {
        ready: Promise.resolve().then(() => {
          fontsResolved = true
        }),
      },
      createElement: (tag: string) => {
        expect(tag).toBe("canvas")
        const mock = createMock2dContext(0, 0)
        const canvas = {
          width: 0,
          height: 0,
          getContext: (type: string) => {
            if (type !== "2d") return null
            createdCanvases.push({
              get width() {
                return canvas.width
              },
              get height() {
                return canvas.height
              },
              scaleCalls: mock.scaleCalls,
            })
            return mock.ctx
          },
          toBlob: (cb: (blob: Blob | null) => void, mimeType?: string) => {
            expect(mimeType).toBe("image/png")
            cb(
              new Blob([new Uint8Array([137, 80, 78, 71])], {
                type: "image/png",
              }),
            )
          },
        }
        return canvas
      },
    }
    URL.createObjectURL = () => "blob:mock-png"

    const result = await exportStaticPng({
      width: 800,
      height: 580,
      framing: "social",
      palette: PAPER_PALETTE,
      title: "Home FC vs Away FC",
      sequenceLabel: "Events 1–2",
      homeTeam: "Home FC",
      awayTeam: "Away FC",
      mirroredTeam: "Away FC",
      showRails: true,
      showCaptionBar: true,
      events: [makeSampleEvent()],
      selectedEventId: "evt-1",
    })

    expect(fontsResolved).toBe(true)
    expect(createdCanvases[0].width).toBe(1600)
    expect(createdCanvases[0].height).toBe(1160)
    expect(createdCanvases[0].scaleCalls).toContainEqual([2, 2])
    expect(result.format).toBe("png")
    expect(result.frameCount).toBe(1)
    expect(result.byteLength).toBe(4)
    expect(result.url).toBe("blob:mock-png")
    expect(result.filename).toBe("home-fc-vs-away-fc-events-1-2.png")
  })

  test("renders paused animated timeline sample when timeline is provided", async () => {
    const mock = createMock2dContext(800, 580)
    g.document = {
      createElement: () => ({
        width: 0,
        height: 0,
        getContext: () => mock.ctx,
        toBlob: (cb: (blob: Blob | null) => void) =>
          cb(new Blob([new Uint8Array([1, 2])], { type: "image/png" })),
      }),
    }
    URL.createObjectURL = () => "blob:mock-anim-png"

    const timeline = makeTwoEventTimeline()
    const result = await exportStaticPng({
      width: 800,
      height: 580,
      framing: "plate",
      palette: PAPER_PALETTE,
      title: "Home FC vs Away FC",
      sequenceLabel: "Events 1–2",
      homeTeam: "Home FC",
      awayTeam: "Away FC",
      mirroredTeam: null,
      showRails: false,
      showCaptionBar: true,
      timeline,
      sampleTimeMs: 400,
      trailStyle: "full",
    })

    expect(result.format).toBe("png")
    expect(result.frameCount).toBe(1)
  })
})

describe("startAnimatedExport", () => {
  test("posts a single render-offscreen message, terminates on cancel, and rejects with AbortError", async () => {
    const postedMessages: unknown[] = []
    let terminated = false

    class MockWorker {
      onmessage: ((event: MessageEvent) => void) | null = null
      onerror: ((event: ErrorEvent) => void) | null = null

      postMessage(message: unknown) {
        postedMessages.push(message)
      }

      terminate() {
        terminated = true
      }
    }

    g.OffscreenCanvas = class {}
    g.Worker = MockWorker

    const handle = startAnimatedExport(
      makeTwoEventTimeline(),
      makeSettings(),
      makeContext(),
      () => {},
    )

    expect(postedMessages).toHaveLength(1)
    const firstMessage = postedMessages[0] as Record<string, unknown>
    expect(firstMessage.type).toBe("render-offscreen")
    expect("frameBuffers" in firstMessage).toBe(false)

    handle.cancel()
    expect(terminated).toBe(true)

    let caughtError: unknown = null
    try {
      await handle.promise
    } catch (error) {
      caughtError = error
    }
    expect(caughtError).toBeInstanceOf(DOMException)
    expect((caughtError as DOMException).name).toBe("AbortError")
  })

  test("relays progress and resolves MediaExportResult on worker done message", async () => {
    let activeWorker: {
      onmessage: ((event: MessageEvent<WorkerOutboundMessage>) => void) | null
    } | null = null
    let terminated = false

    class MockWorker {
      onmessage: ((event: MessageEvent<WorkerOutboundMessage>) => void) | null =
        null
      onerror: ((event: ErrorEvent) => void) | null = null

      constructor() {
        activeWorker = this
      }

      postMessage() {}

      terminate() {
        terminated = true
      }
    }

    g.OffscreenCanvas = class {}
    g.Worker = MockWorker
    URL.createObjectURL = () => "blob:mock-gif"

    const progressUpdates: Array<[number, number]> = []
    const handle = startAnimatedExport(
      makeTwoEventTimeline(),
      makeSettings({ width: 801, height: 581, format: "mp4" }),
      makeContext(),
      (done, total) => progressUpdates.push([done, total]),
    )

    activeWorker?.onmessage?.({
      data: { type: "progress", done: 1, total: 2 },
    } as MessageEvent<WorkerOutboundMessage>)
    activeWorker?.onmessage?.({
      data: {
        type: "done",
        buffer: new Uint8Array([0, 0, 0, 20, 0x66, 0x74, 0x79, 0x70]).buffer,
        mimeType: "video/mp4",
        frameCount: 2,
      },
    } as MessageEvent<WorkerOutboundMessage>)

    const result = await handle.promise
    expect(terminated).toBe(true)
    expect(progressUpdates).toEqual([[1, 2]])
    expect(result.format).toBe("mp4")
    expect(result.frameCount).toBe(2)
    expect(result.byteLength).toBe(8)
    expect(result.filename).toBe("home-fc-vs-away-fc-events-1-2.mp4")
  })

  test("uses chunked init-stream/push-frame/finish-stream fallback when OffscreenCanvas is unavailable", async () => {
    const postedMessages: WorkerInboundMessage[] = []
    let activeWorker: {
      onmessage: ((event: MessageEvent<WorkerOutboundMessage>) => void) | null
    } | null = null

    class MockWorker {
      onmessage: ((event: MessageEvent<WorkerOutboundMessage>) => void) | null =
        null
      onerror: ((event: ErrorEvent) => void) | null = null

      constructor() {
        activeWorker = this
      }

      postMessage(message: WorkerInboundMessage) {
        postedMessages.push(message)
        if (message.type === "finish-stream") {
          queueMicrotask(() => {
            this.onmessage?.({
              data: {
                type: "done",
                buffer: new Uint8Array([0x47, 0x49, 0x46, 0x38, 0x39, 0x61])
                  .buffer,
                mimeType: "image/gif",
                frameCount: 1,
              },
            } as MessageEvent<WorkerOutboundMessage>)
          })
        }
      }

      terminate() {}
    }

    delete g.OffscreenCanvas
    g.Worker = MockWorker
    g.document = {
      createElement: () => {
        const canvas = {
          width: 0,
          height: 0,
          getContext: () =>
            createMock2dContext(canvas.width, canvas.height).ctx,
        }
        return canvas
      },
    }
    URL.createObjectURL = () => "blob:mock-fallback-gif"

    const timeline = makeTwoEventTimeline()
    const handle = startAnimatedExport(
      timeline,
      makeSettings({ format: "gif", fps: 15, speed: 2 }),
      makeContext(),
      () => {},
    )

    const result = await handle.promise
    expect(activeWorker).not.toBeNull()
    expect(postedMessages[0]?.type).toBe("init-stream")
    expect(
      (
        postedMessages[0] as Extract<
          WorkerInboundMessage,
          { type: "init-stream" }
        >
      ).sampleFrames,
    ).toHaveLength(3)
    const pushCount = postedMessages.filter(
      (m) => m.type === "push-frame",
    ).length
    expect(pushCount).toBeGreaterThanOrEqual(8)
    expect(postedMessages[postedMessages.length - 1]?.type).toBe(
      "finish-stream",
    )
    expect(result.format).toBe("gif")
  })
})

describe("mediaExport.worker", () => {
  let cachedWorkerHandler:
    | ((event: MessageEvent<WorkerInboundMessage>) => void)
    | null = null

  async function loadWorkerWithCapture() {
    const outbound: WorkerOutboundMessage[] = []
    g.postMessage = (message: WorkerOutboundMessage) => {
      outbound.push(message)
    }
    if (!cachedWorkerHandler) {
      await import("../../src/workers/mediaExport.worker")
      cachedWorkerHandler = g.onmessage as (
        event: MessageEvent<WorkerInboundMessage>,
      ) => void
    }
    return { handler: cachedWorkerHandler, outbound }
  }

  function waitForDoneOrError(
    outbound: WorkerOutboundMessage[],
  ): Promise<WorkerOutboundMessage> {
    return new Promise((resolve) => {
      const check = () => {
        const terminal = outbound.find(
          (m) => m.type === "done" || m.type === "error",
        )
        if (terminal) {
          resolve(terminal)
          return
        }
        setTimeout(check, 5)
      }
      check()
    })
  }

  test("render-offscreen GIF streams frames into valid GIF89a bytes", async () => {
    const { MockOffscreenCanvas } = createMockOffscreenCanvasClass()
    g.OffscreenCanvas = MockOffscreenCanvas

    const { handler, outbound } = await loadWorkerWithCapture()
    handler({
      data: {
        type: "render-offscreen",
        format: "gif",
        width: 120,
        height: 80,
        fps: 15,
        totalFrames: 4,
        speed: 1,
        trailStyle: "fading",
        framing: "plate",
        showRails: true,
        showCaptionBar: true,
        timeline: makeTwoEventTimeline(),
        context: makeContext(),
      },
    } as MessageEvent<WorkerInboundMessage>)

    const terminal = await waitForDoneOrError(outbound)
    expect(terminal.type).toBe("done")
    const done = terminal as Extract<WorkerOutboundMessage, { type: "done" }>
    expect(done.mimeType).toBe("image/gif")
    expect(done.frameCount).toBeGreaterThanOrEqual(1)

    const bytes = new Uint8Array(done.buffer)
    expect(String.fromCharCode(...bytes.slice(0, 6))).toBe("GIF89a")
    expect(bytes[bytes.length - 1]).toBe(0x3b)

    const progressMsgs = outbound.filter((m) => m.type === "progress")
    expect(progressMsgs).toHaveLength(4)
  })

  test("render-offscreen MP4 snaps odd dimensions, encodes and closes VideoFrames, and muxes fastStart MP4", async () => {
    const { MockOffscreenCanvas, instances } = createMockOffscreenCanvasClass()
    g.OffscreenCanvas = MockOffscreenCanvas

    let configuredWidth = 0
    let configuredHeight = 0
    let configuredBitrate = 0
    let closedFrameCount = 0
    let flushed = false
    let encoderClosed = false
    const encodedKeyFlags: boolean[] = []

    class MockVideoFrame {
      timestamp: number
      duration: number
      constructor(
        _source: unknown,
        init: { timestamp: number; duration: number },
      ) {
        this.timestamp = init.timestamp
        this.duration = init.duration
      }
      close() {
        closedFrameCount += 1
      }
    }

    class MockEncodedVideoChunk {
      type: "key" | "delta"
      timestamp: number
      duration: number
      byteLength: number
      private payload: Uint8Array

      constructor(init: {
        type: "key" | "delta"
        timestamp: number
        duration: number
        payload: Uint8Array
      }) {
        this.type = init.type
        this.timestamp = init.timestamp
        this.duration = init.duration
        this.payload = init.payload
        this.byteLength = init.payload.byteLength
      }

      copyTo(dest: Uint8Array | ArrayBuffer) {
        const view = dest instanceof ArrayBuffer ? new Uint8Array(dest) : dest
        view.set(this.payload)
      }
    }

    class MockVideoEncoder {
      static async isConfigSupported(config: { codec: string }) {
        return { supported: config.codec === "avc1.42001f" }
      }

      private output: (
        chunk: EncodedVideoChunk,
        meta?: EncodedVideoChunkMetadata,
      ) => void

      constructor(init: {
        output: (
          chunk: EncodedVideoChunk,
          meta?: EncodedVideoChunkMetadata,
        ) => void
      }) {
        this.output = init.output
      }

      configure(config: { width: number; height: number; bitrate: number }) {
        configuredWidth = config.width
        configuredHeight = config.height
        configuredBitrate = config.bitrate
      }

      encode(frame: MockVideoFrame, options?: { keyFrame?: boolean }) {
        const isKey = Boolean(options?.keyFrame)
        encodedKeyFlags.push(isKey)
        const payload = new Uint8Array([0, 0, 0, 2, 0x65, 0x88])
        const chunk = new MockEncodedVideoChunk({
          type: isKey ? "key" : "delta",
          timestamp: frame.timestamp,
          duration: frame.duration,
          payload,
        }) as unknown as EncodedVideoChunk

        this.output(
          chunk,
          isKey
            ? {
                decoderConfig: {
                  codec: "avc1.42001f",
                  description: new Uint8Array([
                    1, 0x42, 0, 0x1f, 0xff, 0xe1, 0, 4, 0x67, 0x42, 0, 0x1f, 1,
                    0, 4, 0x68, 0xce, 0x3c, 0x80,
                  ]),
                },
              }
            : undefined,
        )
      }

      async flush() {
        flushed = true
      }

      close() {
        encoderClosed = true
      }
    }

    g.EncodedVideoChunk = MockEncodedVideoChunk
    g.VideoFrame = MockVideoFrame
    g.VideoEncoder = MockVideoEncoder

    const { handler, outbound } = await loadWorkerWithCapture()
    handler({
      data: {
        type: "render-offscreen",
        format: "mp4",
        width: 801,
        height: 581,
        fps: 15,
        totalFrames: 3,
        speed: 1,
        trailStyle: "fading",
        framing: "plate",
        showRails: true,
        showCaptionBar: true,
        timeline: makeTwoEventTimeline(),
        context: makeContext(),
      },
    } as MessageEvent<WorkerInboundMessage>)

    const terminal = await waitForDoneOrError(outbound)
    expect(terminal.type).toBe("done")
    const done = terminal as Extract<WorkerOutboundMessage, { type: "done" }>
    expect(done.mimeType).toBe("video/mp4")
    expect(done.frameCount).toBe(3)
    expect(configuredWidth).toBe(800)
    expect(configuredHeight).toBe(580)
    expect(configuredBitrate).toBe(2_500_000)
    expect(instances[0].width).toBe(800)
    expect(instances[0].height).toBe(580)
    expect(closedFrameCount).toBe(3)
    expect(encodedKeyFlags).toEqual([true, false, false])
    expect(flushed).toBe(true)
    expect(encoderClosed).toBe(true)

    const bytes = new Uint8Array(done.buffer)
    expect(String.fromCharCode(...bytes.slice(4, 8))).toBe("ftyp")
  })

  test("init-stream / push-frame / finish-stream produces valid GIF89a bytes", async () => {
    const { handler, outbound } = await loadWorkerWithCapture()
    const makeRgba = (r: number) => {
      const arr = new Uint8ClampedArray(16 * 16 * 4)
      for (let i = 0; i < arr.length; i += 4) {
        arr[i] = r
        arr[i + 1] = 40
        arr[i + 2] = 60
        arr[i + 3] = 255
      }
      return arr.buffer
    }

    handler({
      data: {
        type: "init-stream",
        format: "gif",
        width: 16,
        height: 16,
        fps: 15,
        totalFrames: 2,
        sampleFrames: [makeRgba(10), makeRgba(200)],
      },
    } as MessageEvent<WorkerInboundMessage>)

    handler({
      data: { type: "push-frame", index: 0, buffer: makeRgba(10) },
    } as MessageEvent<WorkerInboundMessage>)
    handler({
      data: { type: "push-frame", index: 1, buffer: makeRgba(200) },
    } as MessageEvent<WorkerInboundMessage>)
    handler({
      data: { type: "finish-stream" },
    } as MessageEvent<WorkerInboundMessage>)

    const terminal = await waitForDoneOrError(outbound)
    expect(terminal.type).toBe("done")
    const done = terminal as Extract<WorkerOutboundMessage, { type: "done" }>
    const bytes = new Uint8Array(done.buffer)
    expect(String.fromCharCode(...bytes.slice(0, 6))).toBe("GIF89a")
    expect(bytes[bytes.length - 1]).toBe(0x3b)
  })

  test("render-offscreen MP4 skips codec re-probing when codec is pre-probed and respects encodeQueueSize backpressure", async () => {
    const { MockOffscreenCanvas } = createMockOffscreenCanvasClass()
    g.OffscreenCanvas = MockOffscreenCanvas

    let probeCalled = false
    let configuredCodec = ""
    let queueWaitObserved = false

    class MockVideoFrame {
      timestamp: number
      duration: number
      constructor(
        _source: unknown,
        init: { timestamp: number; duration: number },
      ) {
        this.timestamp = init.timestamp
        this.duration = init.duration
      }
      close() {}
    }

    class MockEncodedVideoChunk {
      type: "key" | "delta"
      timestamp: number
      duration: number
      byteLength: number
      private payload: Uint8Array
      constructor(init: {
        type: "key" | "delta"
        timestamp: number
        duration: number
        payload: Uint8Array
      }) {
        this.type = init.type
        this.timestamp = init.timestamp
        this.duration = init.duration
        this.payload = init.payload
        this.byteLength = init.payload.byteLength
      }
      copyTo(dest: Uint8Array | ArrayBuffer) {
        const view = dest instanceof ArrayBuffer ? new Uint8Array(dest) : dest
        view.set(this.payload)
      }
    }

    class MockVideoEncoder {
      static async isConfigSupported() {
        probeCalled = true
        return { supported: true }
      }

      encodeQueueSize = 0
      private listeners = new Map<string, Set<() => void>>()
      private output: (
        chunk: EncodedVideoChunk,
        meta?: EncodedVideoChunkMetadata,
      ) => void

      constructor(init: {
        output: (
          chunk: EncodedVideoChunk,
          meta?: EncodedVideoChunkMetadata,
        ) => void
      }) {
        this.output = init.output
      }

      addEventListener(type: string, listener: () => void) {
        const set = this.listeners.get(type) ?? new Set()
        set.add(listener)
        this.listeners.set(type, set)
      }

      removeEventListener(type: string, listener: () => void) {
        this.listeners.get(type)?.delete(listener)
      }

      configure(config: { codec: string }) {
        configuredCodec = config.codec
      }

      encode(frame: MockVideoFrame, options?: { keyFrame?: boolean }) {
        this.encodeQueueSize = 8
        const isKey = Boolean(options?.keyFrame)
        const payload = new Uint8Array([0, 0, 0, 2, 0x65, 0x88])
        const chunk = new MockEncodedVideoChunk({
          type: isKey ? "key" : "delta",
          timestamp: frame.timestamp,
          duration: frame.duration,
          payload,
        }) as unknown as EncodedVideoChunk

        this.output(
          chunk,
          isKey
            ? {
                decoderConfig: {
                  codec: configuredCodec,
                  description: new Uint8Array([
                    1, 0x64, 0, 0x28, 0xff, 0xe1, 0, 4, 0x67, 0x64, 0, 0x28, 1,
                    0, 4, 0x68, 0xce, 0x3c, 0x80,
                  ]),
                },
              }
            : undefined,
        )

        queueMicrotask(() => {
          queueWaitObserved = true
          this.encodeQueueSize = 0
          for (const listener of [...(this.listeners.get("dequeue") ?? [])]) {
            listener()
          }
        })
      }

      async flush() {}
      close() {}
    }

    g.EncodedVideoChunk = MockEncodedVideoChunk
    g.VideoFrame = MockVideoFrame
    g.VideoEncoder = MockVideoEncoder

    const { handler, outbound } = await loadWorkerWithCapture()
    handler({
      data: {
        type: "render-offscreen",
        format: "mp4",
        width: 1280,
        height: 920,
        fps: 30,
        totalFrames: 3,
        speed: 1,
        trailStyle: "fading",
        framing: "plate",
        showRails: true,
        showCaptionBar: true,
        codec: "avc1.640028",
        timeline: makeTwoEventTimeline(),
        context: makeContext(),
      },
    } as MessageEvent<WorkerInboundMessage>)

    const terminal = await waitForDoneOrError(outbound)
    expect(terminal.type).toBe("done")
    expect(probeCalled).toBe(false)
    expect(configuredCodec).toBe("avc1.640028")
    expect(queueWaitObserved).toBe(true)
  })

  test("finish-stream closes MP4 encoder once when flush rejects", async () => {
    let closeCount = 0

    class MockVideoEncoder {
      static async isConfigSupported() {
        return { supported: true }
      }
      configure() {}
      encode() {}
      async flush() {
        throw new Error("flush failed")
      }
      close() {
        closeCount += 1
      }
    }

    g.VideoEncoder = MockVideoEncoder

    const { handler, outbound } = await loadWorkerWithCapture()
    handler({
      data: {
        type: "init-stream",
        format: "mp4",
        width: 640,
        height: 460,
        fps: 30,
        totalFrames: 1,
        codec: "avc1.640028",
      },
    } as MessageEvent<WorkerInboundMessage>)
    handler({
      data: { type: "finish-stream" },
    } as MessageEvent<WorkerInboundMessage>)

    const terminal = await waitForDoneOrError(outbound)
    expect(terminal).toEqual({ type: "error", message: "flush failed" })
    expect(closeCount).toBe(1)
  })
})
