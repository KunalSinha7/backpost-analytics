import {
  type BallSegment,
  type BallTimeline,
  PITCH_LENGTH,
  PITCH_WIDTH,
  resolvePitchPoint,
  type TimelineSample,
} from "@/lib/pitchAnimation"

export interface Player360Options {
  showPlayers: boolean
  showCameraCone: boolean
  showMotionTails: boolean
  interpolateMotion: boolean
}

export const DEFAULT_PLAYER_360_OPTIONS: Player360Options = {
  showPlayers: true,
  showCameraCone: true,
  showMotionTails: true,
  interpolateMotion: true,
}

export type PlayerSourceKind = "360" | "shot_freeze_frame" | "none"

export interface RenderedPlayerDot {
  key: string
  x: number
  y: number
  isHome: boolean
  isKeeper: boolean
  isActor: boolean
  isRecipient: boolean
  jerseyNumber: number | null
  opacity: number
  tailX?: number
  tailY?: number
}

export interface PlayerFrameSample {
  players: RenderedPlayerDot[]
  visibleArea: number[] | null
  source: PlayerSourceKind
}

interface NormalizedPlayer {
  trackId: number
  x: number
  y: number
  isHome: boolean
  isKeeper: boolean
  isActor: boolean
  isRecipient: boolean
  explicitJersey: number | null
}

interface JerseyPin {
  segmentIndex: number
  jerseyNumber: number
}

interface FrameTransitionLink {
  currIndex: number
  nextIndex: number
  isMatched: boolean
}

interface NormalizedFrame {
  source: PlayerSourceKind
  cutWindowId: number
  possessingIsHome: boolean
  players: NormalizedPlayer[]
  visibleArea: number[] | null
  nextMatchesByCurr: Map<number, number>
  matchedNextIndices: Set<number>
}

export interface PlayerTimelineModel {
  frames: NormalizedFrame[]
  trackPinsByWindow: Map<string, JerseyPin[]>
}

const MAX_SPEED_YDS_PER_SEC = 12
const MIN_MATCH_DT_SEC = 0.35
const MAX_MATCH_DT_SEC = 3.0
const DEFENDING_OPACITY = 0.82
const MOTION_TAIL_MIN_YDS = 0.6
const MOTION_TAIL_FACTOR = 0.72
const POLYGON_SAMPLE_COUNT = 24

export function solveMinCostAssignment(costMatrix: number[][]): number[] {
  const rows = costMatrix.length
  if (rows === 0) return []
  const cols = costMatrix[0].length
  if (cols === 0) return Array(rows).fill(-1)

  let maxFiniteCost = 0
  for (let i = 0; i < rows; i += 1) {
    for (let j = 0; j < cols; j += 1) {
      const value = costMatrix[i][j]
      if (Number.isFinite(value) && value > maxFiniteCost) {
        maxFiniteCost = value
      }
    }
  }
  const dummyCost = maxFiniteCost + 1

  const n = Math.max(rows, cols)
  const u = new Float64Array(n + 1)
  const v = new Float64Array(n + 1)
  const p = new Int32Array(n + 1)
  const way = new Int32Array(n + 1)

  for (let i = 1; i <= n; i += 1) {
    p[0] = i
    let j0 = 0
    const minv = new Float64Array(n + 1).fill(Number.POSITIVE_INFINITY)
    const used = new Uint8Array(n + 1)

    do {
      used[j0] = 1
      const i0 = p[j0]
      let delta = Number.POSITIVE_INFINITY
      let j1 = 0
      for (let j = 1; j <= n; j += 1) {
        if (used[j]) continue
        const rawCost =
          i0 <= rows && j <= cols ? costMatrix[i0 - 1][j - 1] : dummyCost
        const cur = rawCost - u[i0] - v[j]
        if (cur < minv[j]) {
          minv[j] = cur
          way[j] = j0
        }
        if (minv[j] < delta) {
          delta = minv[j]
          j1 = j
        }
      }
      if (j1 === 0) break
      for (let j = 0; j <= n; j += 1) {
        if (used[j]) {
          u[p[j]] += delta
          v[j] -= delta
        } else {
          minv[j] -= delta
        }
      }
      j0 = j1
    } while (p[j0] !== 0)

    do {
      const j1 = way[j0]
      p[j0] = p[j1]
      j0 = j1
    } while (j0 !== 0)
  }

  const assignment = Array<number>(rows).fill(-1)
  for (let j = 1; j <= n; j += 1) {
    const i = p[j]
    if (i >= 1 && i <= rows && j <= cols) {
      assignment[i - 1] = j - 1
    }
  }
  return assignment
}

function lookupJersey(
  jerseyByPlayerId: Record<string, number> | undefined,
  jerseyByPlayerName: Record<string, number> | undefined,
  playerId: string | null | undefined,
  playerName: string | null | undefined,
): number | null {
  if (playerId && jerseyByPlayerId?.[playerId] != null) {
    return jerseyByPlayerId[playerId]
  }
  if (playerName && jerseyByPlayerName?.[playerName] != null) {
    return jerseyByPlayerName[playerName]
  }
  return null
}

function computePolygonArea(points: Array<[number, number]>): number {
  let area = 0
  for (let i = 0; i < points.length; i += 1) {
    const [x1, y1] = points[i]
    const [x2, y2] = points[(i + 1) % points.length]
    area += x1 * y2 - x2 * y1
  }
  return area * 0.5
}

function resamplePolygon(
  flatCoords: number[],
  mirror: boolean,
): number[] | null {
  if (flatCoords.length < 6) return null
  const points: Array<[number, number]> = []
  for (let i = 0; i + 1 < flatCoords.length; i += 2) {
    points.push(resolvePitchPoint(flatCoords[i], flatCoords[i + 1], mirror))
  }
  if (points.length < 3) return null

  const first = points[0]
  const last = points[points.length - 1]
  if (Math.hypot(first[0] - last[0], first[1] - last[1]) < 1e-3) {
    points.pop()
  }
  if (points.length < 3) return null

  if (computePolygonArea(points) < 0) {
    points.reverse()
  }

  let startIdx = 0
  let bestDist = Number.POSITIVE_INFINITY
  for (let i = 0; i < points.length; i += 1) {
    const d = Math.hypot(points[i][0], points[i][1])
    if (d < bestDist) {
      bestDist = d
      startIdx = i
    }
  }
  const ordered = [...points.slice(startIdx), ...points.slice(0, startIdx)]

  const cumLen = [0]
  let totalLen = 0
  for (let i = 0; i < ordered.length; i += 1) {
    const a = ordered[i]
    const b = ordered[(i + 1) % ordered.length]
    totalLen += Math.hypot(b[0] - a[0], b[1] - a[1])
    cumLen.push(totalLen)
  }
  if (totalLen < 1e-3) return null

  const sampled: number[] = []
  let edgeIdx = 0
  for (let s = 0; s < POLYGON_SAMPLE_COUNT; s += 1) {
    const target = (s / POLYGON_SAMPLE_COUNT) * totalLen
    while (edgeIdx < ordered.length - 1 && cumLen[edgeIdx + 1] < target) {
      edgeIdx += 1
    }
    const segStart = cumLen[edgeIdx]
    const segLen = Math.max(1e-6, cumLen[edgeIdx + 1] - segStart)
    const t = Math.max(0, Math.min(1, (target - segStart) / segLen))
    const a = ordered[edgeIdx]
    const b = ordered[(edgeIdx + 1) % ordered.length]
    sampled.push(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
  }
  return sampled
}

function matchPlayersBetweenFrames(
  prevPlayers: NormalizedPlayer[],
  nextPlayers: NormalizedPlayer[],
  maxDist: number,
  nextTrackId: () => number,
): FrameTransitionLink[] {
  const links: FrameTransitionLink[] = []
  const matchedNext = new Set<number>()
  const groups: Array<[boolean, boolean]> = [
    [true, false],
    [true, true],
    [false, false],
    [false, true],
  ]

  for (const [isHome, isKeeper] of groups) {
    const prevIndices: number[] = []
    const nextIndices: number[] = []
    for (let i = 0; i < prevPlayers.length; i += 1) {
      if (
        prevPlayers[i].isHome === isHome &&
        prevPlayers[i].isKeeper === isKeeper
      ) {
        prevIndices.push(i)
      }
    }
    for (let j = 0; j < nextPlayers.length; j += 1) {
      if (
        nextPlayers[j].isHome === isHome &&
        nextPlayers[j].isKeeper === isKeeper
      ) {
        nextIndices.push(j)
      }
    }
    if (prevIndices.length === 0 || nextIndices.length === 0) continue

    const matrix: number[][] = prevIndices.map((pi) => {
      const p = prevPlayers[pi]
      return nextIndices.map((nj) => {
        const q = nextPlayers[nj]
        const dist = Math.hypot(q.x - p.x, q.y - p.y)
        return dist <= maxDist ? dist : maxDist * 100
      })
    })

    const assigned = solveMinCostAssignment(matrix)
    for (let r = 0; r < prevIndices.length; r += 1) {
      const c = assigned[r]
      if (c < 0 || c >= nextIndices.length) continue
      const prevIdx = prevIndices[r]
      const nextIdx = nextIndices[c]
      const dist = Math.hypot(
        nextPlayers[nextIdx].x - prevPlayers[prevIdx].x,
        nextPlayers[nextIdx].y - prevPlayers[prevIdx].y,
      )
      if (dist <= maxDist) {
        nextPlayers[nextIdx].trackId = prevPlayers[prevIdx].trackId
        matchedNext.add(nextIdx)
        links.push({ currIndex: prevIdx, nextIndex: nextIdx, isMatched: true })
      }
    }
  }

  for (let j = 0; j < nextPlayers.length; j += 1) {
    if (!matchedNext.has(j)) {
      nextPlayers[j].trackId = nextTrackId()
    }
  }

  return links
}

function getPossessingIsHome(segment: BallSegment, homeTeam: string): boolean {
  const possessingTeam =
    segment.event.possession_team_name ?? segment.event.team
  return possessingTeam === homeTeam
}

function buildTrackPinKey(cutWindowId: number, trackId: number): string {
  return `${cutWindowId}:${trackId}`
}

function recordPin(
  trackPinsByWindow: Map<string, JerseyPin[]>,
  cutWindowId: number,
  trackId: number,
  segmentIndex: number,
  jerseyNumber: number,
): void {
  const key = buildTrackPinKey(cutWindowId, trackId)
  const existing = trackPinsByWindow.get(key)
  if (existing) {
    existing.push({ segmentIndex, jerseyNumber })
  } else {
    trackPinsByWindow.set(key, [{ segmentIndex, jerseyNumber }])
  }
}

function markRecipientPlayer(
  players: NormalizedPlayer[],
  segment: BallSegment,
  actorIsHome: boolean,
): NormalizedPlayer | null {
  if (!segment.event.pass_recipient || !segment.hasTravel) return null
  let best: NormalizedPlayer | null = null
  let bestDist = 8.0
  for (const player of players) {
    if (player.isHome !== actorIsHome || player.isActor) continue
    const dist = Math.hypot(player.x - segment.endX, player.y - segment.endY)
    if (dist < bestDist) {
      bestDist = dist
      best = player
    }
  }
  if (best) {
    best.isRecipient = true
  }
  return best
}

export function resolveFrame360Mirror(segment: BallSegment): boolean {
  const actor = segment.frame360?.freeze_frame.find((entry) => entry.actor)
  const { location_x: eventX, location_y: eventY } = segment.event
  if (!actor || eventX == null || eventY == null) {
    return segment.mirror
  }
  const distSame = Math.hypot(
    actor.location[0] - eventX,
    actor.location[1] - eventY,
  )
  const distFlipped = Math.hypot(
    actor.location[0] - (PITCH_LENGTH - eventX),
    actor.location[1] - (PITCH_WIDTH - eventY),
  )
  if (distSame > 10 && distFlipped + 5 < distSame) {
    return !segment.mirror
  }
  return segment.mirror
}

export function buildPlayerTimelineModel(
  timeline: BallTimeline,
  homeTeam: string,
  jerseyByPlayerId?: Record<string, number>,
  jerseyByPlayerName?: Record<string, number>,
): PlayerTimelineModel {
  const frames: NormalizedFrame[] = []
  const trackPinsByWindow = new Map<string, JerseyPin[]>()
  let trackSeq = 1
  let cutWindowId = 0
  const allocTrackId = () => {
    const id = trackSeq
    trackSeq += 1
    return id
  }

  for (let i = 0; i < timeline.segments.length; i += 1) {
    const segment = timeline.segments[i]
    if (i > 0 && segment.isCut) {
      cutWindowId += 1
    }

    const actorIsHome = segment.event.team === homeTeam
    const possessingIsHome = getPossessingIsHome(segment, homeTeam)
    const actorJersey = lookupJersey(
      jerseyByPlayerId,
      jerseyByPlayerName,
      segment.event.player_id,
      segment.event.player,
    )
    const recipientJersey = lookupJersey(
      jerseyByPlayerId,
      jerseyByPlayerName,
      null,
      segment.event.pass_recipient,
    )

    if (segment.frame360) {
      const frameMirror = resolveFrame360Mirror(segment)
      const players: NormalizedPlayer[] = segment.frame360.freeze_frame.map(
        (entry) => {
          const [x, y] = resolvePitchPoint(
            entry.location[0],
            entry.location[1],
            frameMirror,
          )
          return {
            trackId: 0,
            x,
            y,
            isHome: entry.teammate ? actorIsHome : !actorIsHome,
            isKeeper: entry.keeper,
            isActor: entry.actor,
            isRecipient: false,
            explicitJersey: null,
          }
        },
      )

      const recipient = markRecipientPlayer(players, segment, actorIsHome)
      const prevFrame = i > 0 && !segment.isCut ? frames[i - 1] : null

      if (prevFrame && prevFrame.source === "360") {
        const dtSec = Math.max(
          MIN_MATCH_DT_SEC,
          Math.min(
            MAX_MATCH_DT_SEC,
            timeline.segments[i - 1].durationMs / 1000,
          ),
        )
        const maxDist = MAX_SPEED_YDS_PER_SEC * dtSec
        const links = matchPlayersBetweenFrames(
          prevFrame.players,
          players,
          maxDist,
          allocTrackId,
        )
        for (const link of links) {
          prevFrame.nextMatchesByCurr.set(link.currIndex, link.nextIndex)
          prevFrame.matchedNextIndices.add(link.nextIndex)
        }
      } else {
        for (const player of players) {
          player.trackId = allocTrackId()
        }
      }

      if (actorJersey != null) {
        const actor = players.find((p) => p.isActor)
        if (actor) {
          recordPin(
            trackPinsByWindow,
            cutWindowId,
            actor.trackId,
            i,
            actorJersey,
          )
        }
      }
      if (recipient && recipientJersey != null) {
        recordPin(
          trackPinsByWindow,
          cutWindowId,
          recipient.trackId,
          i,
          recipientJersey,
        )
      }

      frames.push({
        source: "360",
        cutWindowId,
        possessingIsHome,
        players,
        visibleArea: resamplePolygon(
          segment.frame360.visible_area,
          frameMirror,
        ),
        nextMatchesByCurr: new Map(),
        matchedNextIndices: new Set(),
      })
      continue
    }

    if (segment.shotFreezeFrame && segment.shotFreezeFrame.length > 0) {
      const players: NormalizedPlayer[] = segment.shotFreezeFrame.map(
        (entry) => {
          const [x, y] = resolvePitchPoint(
            entry.location_x,
            entry.location_y,
            segment.mirror,
          )
          const explicitJersey =
            entry.jersey_number ??
            lookupJersey(
              jerseyByPlayerId,
              jerseyByPlayerName,
              entry.player_id,
              entry.player_name,
            )
          const isActor =
            segment.event.player_id != null &&
            entry.player_id === segment.event.player_id
          return {
            trackId: allocTrackId(),
            x,
            y,
            isHome: entry.is_teammate ? actorIsHome : !actorIsHome,
            isKeeper: entry.is_keeper,
            isActor,
            isRecipient: false,
            explicitJersey,
          }
        },
      )

      if (!players.some((p) => p.isActor)) {
        const shooterAlreadyNear = players.find(
          (p) =>
            p.isHome === actorIsHome &&
            Math.hypot(p.x - segment.startX, p.y - segment.startY) < 1.2,
        )
        if (shooterAlreadyNear) {
          shooterAlreadyNear.isActor = true
          if (
            shooterAlreadyNear.explicitJersey == null &&
            actorJersey != null
          ) {
            shooterAlreadyNear.explicitJersey = actorJersey
          }
        } else {
          players.push({
            trackId: allocTrackId(),
            x: segment.startX,
            y: segment.startY,
            isHome: actorIsHome,
            isKeeper: false,
            isActor: true,
            isRecipient: false,
            explicitJersey: actorJersey,
          })
        }
      }

      frames.push({
        source: "shot_freeze_frame",
        cutWindowId,
        possessingIsHome,
        players,
        visibleArea: null,
        nextMatchesByCurr: new Map(),
        matchedNextIndices: new Set(),
      })
      continue
    }

    frames.push({
      source: "none",
      cutWindowId,
      possessingIsHome,
      players: [],
      visibleArea: null,
      nextMatchesByCurr: new Map(),
      matchedNextIndices: new Set(),
    })
  }

  return { frames, trackPinsByWindow }
}

function resolveJerseyForTrack(
  model: PlayerTimelineModel,
  cutWindowId: number,
  trackId: number,
  segmentIndex: number,
  explicitJersey: number | null,
): number | null {
  if (explicitJersey != null) return explicitJersey
  const pins = model.trackPinsByWindow.get(
    buildTrackPinKey(cutWindowId, trackId),
  )
  if (!pins || pins.length === 0) return null
  let best = pins[0]
  let bestDist = Math.abs(pins[0].segmentIndex - segmentIndex)
  for (let i = 1; i < pins.length; i += 1) {
    const dist = Math.abs(pins[i].segmentIndex - segmentIndex)
    if (dist < bestDist) {
      bestDist = dist
      best = pins[i]
    }
  }
  return best.jerseyNumber
}

function interpolatePolygons(
  a: number[] | null,
  b: number[] | null,
  t: number,
): number[] | null {
  if (!a && !b) return null
  if (!a || !b || a.length !== b.length) return t < 0.5 ? (a ?? b) : (b ?? a)
  const out = new Array<number>(a.length)
  for (let i = 0; i < a.length; i += 1) {
    out[i] = a[i] + (b[i] - a[i]) * t
  }
  return out
}

export function samplePlayersAt(
  model: PlayerTimelineModel,
  sample: TimelineSample,
  options: Player360Options,
): PlayerFrameSample {
  if (!options.showPlayers) {
    return { players: [], visibleArea: null, source: "none" }
  }

  const currIndex = sample.segmentIndex
  const currFrame = model.frames[currIndex]
  if (!currFrame || currFrame.source === "none") {
    return { players: [], visibleArea: null, source: "none" }
  }

  const nextFrame =
    currIndex + 1 < model.frames.length &&
    model.frames[currIndex + 1].cutWindowId === currFrame.cutWindowId
      ? model.frames[currIndex + 1]
      : null

  const canInterpolate =
    options.interpolateMotion &&
    currFrame.source === "360" &&
    nextFrame?.source === "360"

  const t = canInterpolate ? sample.rawProgress : 0
  const players: RenderedPlayerDot[] = []

  for (let i = 0; i < currFrame.players.length; i += 1) {
    const curr = currFrame.players[i]
    const baseOpacity =
      curr.isHome === currFrame.possessingIsHome ? 1 : DEFENDING_OPACITY
    const jerseyNumber = resolveJerseyForTrack(
      model,
      currFrame.cutWindowId,
      curr.trackId,
      currIndex,
      curr.explicitJersey,
    )

    if (canInterpolate && nextFrame) {
      const matchedNextIdx = currFrame.nextMatchesByCurr.get(i)
      if (matchedNextIdx != null) {
        const next = nextFrame.players[matchedNextIdx]
        const x = curr.x + (next.x - curr.x) * t
        const y = curr.y + (next.y - curr.y) * t
        const displacement = Math.hypot(x - curr.x, y - curr.y)
        const showTail =
          options.showMotionTails && displacement >= MOTION_TAIL_MIN_YDS
        players.push({
          key: `t-${curr.trackId}`,
          x,
          y,
          isHome: curr.isHome,
          isKeeper: curr.isKeeper,
          isActor: curr.isActor,
          isRecipient: curr.isRecipient,
          jerseyNumber,
          opacity: baseOpacity,
          tailX: showTail
            ? curr.x + (x - curr.x) * (1 - MOTION_TAIL_FACTOR)
            : undefined,
          tailY: showTail
            ? curr.y + (y - curr.y) * (1 - MOTION_TAIL_FACTOR)
            : undefined,
        })
      } else {
        players.push({
          key: `exit-${curr.trackId}`,
          x: curr.x,
          y: curr.y,
          isHome: curr.isHome,
          isKeeper: curr.isKeeper,
          isActor: curr.isActor,
          isRecipient: curr.isRecipient,
          jerseyNumber,
          opacity: baseOpacity * Math.max(0, 1 - t),
        })
      }
    } else {
      players.push({
        key: `s-${currFrame.source}-${currIndex}-${curr.trackId}`,
        x: curr.x,
        y: curr.y,
        isHome: curr.isHome,
        isKeeper: curr.isKeeper,
        isActor: curr.isActor,
        isRecipient: curr.isRecipient,
        jerseyNumber,
        opacity: baseOpacity,
      })
    }
  }

  if (canInterpolate && nextFrame && t > 0) {
    for (let j = 0; j < nextFrame.players.length; j += 1) {
      if (currFrame.matchedNextIndices.has(j)) continue
      const entering = nextFrame.players[j]
      const baseOpacity =
        entering.isHome === currFrame.possessingIsHome ? 1 : DEFENDING_OPACITY
      const jerseyNumber = resolveJerseyForTrack(
        model,
        nextFrame.cutWindowId,
        entering.trackId,
        currIndex + 1,
        entering.explicitJersey,
      )
      players.push({
        key: `enter-${entering.trackId}`,
        x: entering.x,
        y: entering.y,
        isHome: entering.isHome,
        isKeeper: entering.isKeeper,
        isActor: false,
        isRecipient: false,
        jerseyNumber,
        opacity: baseOpacity * Math.min(1, t),
      })
    }
  }

  const visibleArea = options.showCameraCone
    ? canInterpolate && nextFrame
      ? interpolatePolygons(currFrame.visibleArea, nextFrame.visibleArea, t)
      : currFrame.visibleArea
    : null

  return {
    players,
    visibleArea,
    source: currFrame.source,
  }
}
