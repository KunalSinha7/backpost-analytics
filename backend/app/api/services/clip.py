import uuid

from sqlmodel import Session

from app.api.repositories.event import EventRepository
from app.api.repositories.frame360 import Frame360Repository
from app.core.models.clip import ClipMode, MatchClipPublic
from app.core.models.event import Event, EventPublic
from app.core.models.frame360 import Frame360Public
from app.core.models.match import SoccerMatch

DEFAULT_MAX_CLIP_EVENTS = 14
INDEX_WINDOW_RADIUS = 45
MAX_CONTIGUOUS_INDEX_GAP = 2

CLIMAX_TYPES = frozenset(
    {
        "Shot",
        "Own Goal Against",
        "Offside",
        "Foul Committed",
        "Foul Won",
        "Dispossessed",
        "Miscontrol",
        "Error",
    }
)
TURNOVER_TYPES = frozenset(
    {
        "Duel",
        "Interception",
        "Ball Recovery",
        "Block",
        "Clearance",
        "Goal Keeper",
    }
)
STOPPAGE_TYPES = frozenset(
    {
        "Starting XI",
        "Half Start",
        "Half End",
        "Substitution",
        "Tactical Shift",
        "Injury Stoppage",
        "Bad Behaviour",
        "Player Off",
        "Player On",
        "Referee Ball-Drop",
    }
)
DEAD_BALL_PASS_TYPES = frozenset(
    {"Kick Off", "Throw-in", "Goal Kick", "Corner", "Free Kick"}
)
SHOT_OUTCOME_TYPES = frozenset(
    {"Goal Keeper", "Block", "Clearance", "Own Goal Against"}
)
RECEIPT_FOLLOW_TYPES = frozenset({"Carry", "Pass", "Shot", "Dribble"})
RECEIPT_PREV_TYPES = frozenset({"Pass", "Pressure"})


def _is_spatial(event: Event) -> bool:
    return (event.location_x is not None and event.location_y is not None) or (
        event.ball_location_x is not None and event.ball_location_y is not None
    )


def _is_dead_ball_restart(event: Event) -> bool:
    return (event.type_name == "Pass" and event.pass_type in DEAD_BALL_PASS_TYPES) or (
        event.type_name == "Shot" and event.shot_type == "Penalty"
    )


def _extract_contiguous_play(window: list[Event], anchor_pos: int) -> list[Event]:
    anchor = window[anchor_pos]
    start = anchor_pos
    while start > 0:
        prev_ev = window[start - 1]
        if prev_ev.period != anchor.period or prev_ev.type_name in STOPPAGE_TYPES:
            break
        start -= 1

    end = anchor_pos
    while end + 1 < len(window):
        next_ev = window[end + 1]
        if next_ev.period != anchor.period or next_ev.type_name in STOPPAGE_TYPES:
            break
        end += 1

    return [ev for ev in window[start : end + 1] if _is_spatial(ev)]


def _collapse_redundant_receipts(
    events: list[Event], anchor_id: uuid.UUID
) -> tuple[list[Event], int]:
    kept: list[Event] = []
    dropped = 0
    total = len(events)
    for i, ev in enumerate(events):
        is_collapsible = (
            ev.id != anchor_id
            and ev.type_name == "Ball Receipt*"
            and ev.ball_receipt_outcome != "Incomplete"
            and 0 < i < total - 1
        )
        if is_collapsible:
            prev_ev = events[i - 1]
            next_ev = events[i + 1]
            same_play = (
                prev_ev.period == ev.period == next_ev.period
                and prev_ev.possession == ev.possession == next_ev.possession
                and ev.index - prev_ev.index <= MAX_CONTIGUOUS_INDEX_GAP
                and next_ev.index - ev.index <= MAX_CONTIGUOUS_INDEX_GAP
            )
            if (
                same_play
                and prev_ev.type_name in RECEIPT_PREV_TYPES
                and next_ev.type_name in RECEIPT_FOLLOW_TYPES
            ):
                dropped += 1
                continue
        kept.append(ev)
    return kept, dropped


def _take_shot_outcome(
    events: list[Event], shot_pos: int, shot_index: int
) -> list[Event]:
    outcome: list[Event] = []
    for candidate in events[shot_pos + 1 :]:
        if candidate.index > shot_index + 3 or _is_dead_ball_restart(candidate):
            break
        if candidate.type_name in SHOT_OUTCOME_TYPES:
            outcome.append(candidate)
            if candidate.type_name in {"Goal Keeper", "Block"}:
                break
    return outcome


def _select_climax_window(
    events: list[Event], anchor_pos: int, max_events: int
) -> list[Event]:
    anchor = events[anchor_pos]
    after: list[Event] = []
    if anchor.type_name == "Shot":
        after = _take_shot_outcome(events, anchor_pos, anchor.index)
    elif anchor_pos + 1 < len(events):
        nxt = events[anchor_pos + 1]
        if nxt.index <= anchor.index + 1 and not _is_dead_ball_restart(nxt):
            after = [nxt]

    before_budget = max(0, max_events - 1 - len(after))
    before: list[Event] = []
    same_poss_before = 0
    prev_poss_peeked = 0
    prev_poss: int | None = None

    for idx in range(anchor_pos - 1, -1, -1):
        if len(before) >= before_budget:
            break
        candidate = events[idx]
        if candidate.possession == anchor.possession:
            before.append(candidate)
            same_poss_before += 1
            if _is_dead_ball_restart(candidate):
                break
        elif same_poss_before <= 2 and prev_poss_peeked < 2:
            if prev_poss is None:
                prev_poss = candidate.possession
            elif candidate.possession != prev_poss:
                break
            before.append(candidate)
            prev_poss_peeked += 1
            if _is_dead_ball_restart(candidate):
                break
        else:
            break

    before.reverse()
    return [*before, anchor, *after]


def _select_turnover_window(
    events: list[Event], anchor_pos: int, max_events: int
) -> list[Event]:
    anchor = events[anchor_pos]
    before: list[Event] = []
    prev_poss: int | None = None
    for idx in range(anchor_pos - 1, -1, -1):
        if len(before) >= 3:
            break
        candidate = events[idx]
        if candidate.possession != anchor.possession:
            if prev_poss is None:
                prev_poss = candidate.possession
            elif candidate.possession != prev_poss:
                break
        before.append(candidate)
        if _is_dead_ball_restart(candidate):
            break
    before.reverse()

    after_budget = max(0, max_events - 1 - len(before))
    after: list[Event] = []
    new_poss: int | None = anchor.possession
    new_poss_count = 0

    idx = anchor_pos + 1
    while idx < len(events) and len(after) < after_budget:
        candidate = events[idx]
        if _is_dead_ball_restart(candidate):
            break
        if candidate.possession != new_poss:
            if new_poss == anchor.possession and new_poss_count == 0:
                new_poss = candidate.possession
            elif new_poss_count >= 3:
                break
            else:
                new_poss = candidate.possession
        after.append(candidate)
        new_poss_count += 1
        if candidate.type_name == "Shot":
            after.extend(_take_shot_outcome(events, idx, candidate.index))
            break
        idx += 1

    return [*before, anchor, *after]


def _select_link_window(
    events: list[Event], anchor_pos: int, max_events: int
) -> list[Event]:
    anchor = events[anchor_pos]
    before_all: list[Event] = []
    for idx in range(anchor_pos - 1, -1, -1):
        candidate = events[idx]
        if candidate.possession != anchor.possession:
            break
        before_all.append(candidate)
        if _is_dead_ball_restart(candidate):
            break
    before_all.reverse()

    after_all: list[Event] = []
    for idx in range(anchor_pos + 1, len(events)):
        candidate = events[idx]
        if candidate.possession != anchor.possession or _is_dead_ball_restart(
            candidate
        ):
            break
        after_all.append(candidate)
        if candidate.type_name == "Shot":
            after_all.extend(_take_shot_outcome(events, idx, candidate.index))
            break

    total_budget = max(0, max_events - 1)
    before_target = total_budget // 2
    after_target = total_budget - before_target

    take_before = min(len(before_all), before_target)
    take_after = min(len(after_all), after_target)

    remaining = total_budget - take_before - take_after
    if remaining > 0 and take_before < len(before_all):
        extra = min(remaining, len(before_all) - take_before)
        take_before += extra
        remaining -= extra
    if remaining > 0 and take_after < len(after_all):
        extra = min(remaining, len(after_all) - take_after)
        take_after += extra

    before = before_all[len(before_all) - take_before :] if take_before > 0 else []
    after = after_all[:take_after]
    if after and after[-1].type_name == "Shot":
        shot_ev = after[-1]
        shot_pos = events.index(shot_ev)
        after.extend(_take_shot_outcome(events, shot_pos, shot_ev.index))

    return [*before, anchor, *after]


class ClipService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.event_repo = EventRepository(session)
        self.frame_repo = Frame360Repository(session)

    def get_clip(
        self,
        match_id: uuid.UUID,
        *,
        event_id: uuid.UUID | None = None,
        mode: ClipMode = "clip",
        possession: int | None = None,
        max_events: int = DEFAULT_MAX_CLIP_EVENTS,
    ) -> MatchClipPublic | None:
        if self.session.get(SoccerMatch, match_id) is None:
            return None

        anchor: Event | None = None
        if event_id is not None:
            anchor = self.event_repo.get_by_id(match_id, event_id)
            if anchor is None:
                return None

        selected: list[Event]
        names: dict[uuid.UUID, str]
        collapsed_count = 0
        target_possession = (
            possession
            if possession is not None
            else (anchor.possession if anchor is not None else None)
        )

        if mode == "event":
            if anchor is None:
                return None
            selected = [anchor]
            _, names = self.event_repo.list_index_window(
                match_id, anchor.index, anchor.index
            )
            label = f"{anchor.type_name} {anchor.minute}:{anchor.second:02d}"
        elif mode == "possession":
            if target_possession is None:
                return None
            poss_events, _, names = self.event_repo.list_by_match(
                match_id, limit=1000, possession=target_possession
            )
            selected = [ev for ev in poss_events if _is_spatial(ev)]
            label = f"Possession #{target_possession}"
        else:
            if anchor is None:
                if possession is None:
                    return None
                poss_events, _, _ = self.event_repo.list_by_match(
                    match_id, limit=1000, possession=possession
                )
                spatial_poss = [ev for ev in poss_events if _is_spatial(ev)]
                if not spatial_poss:
                    return None
                shots = [ev for ev in spatial_poss if ev.type_name == "Shot"]
                anchor = shots[-1] if shots else spatial_poss[-1]
                target_possession = anchor.possession

            window, names = self.event_repo.list_index_window(
                match_id,
                max(1, anchor.index - INDEX_WINDOW_RADIUS),
                anchor.index + INDEX_WINDOW_RADIUS,
            )
            anchor_pos = next(
                (i for i, ev in enumerate(window) if ev.id == anchor.id), None
            )
            if anchor_pos is None:
                return None

            contiguous = _extract_contiguous_play(window, anchor_pos)
            collapsed, collapsed_count = _collapse_redundant_receipts(
                contiguous, anchor.id
            )
            collapsed_anchor_pos = next(
                (i for i, ev in enumerate(collapsed) if ev.id == anchor.id), None
            )
            if collapsed_anchor_pos is None:
                selected = [anchor]
            elif anchor.type_name in CLIMAX_TYPES:
                selected = _select_climax_window(
                    collapsed, collapsed_anchor_pos, max_events
                )
            elif anchor.type_name in TURNOVER_TYPES:
                selected = _select_turnover_window(
                    collapsed, collapsed_anchor_pos, max_events
                )
            else:
                selected = _select_link_window(
                    collapsed, collapsed_anchor_pos, max_events
                )

            label = (
                f"{anchor.type_name} clip · Poss #{anchor.possession}"
                if anchor.possession is not None
                else f"{anchor.type_name} clip"
            )

        selected_ids = [ev.id for ev in selected]
        frames: list[Frame360Public] = []
        shot_freeze = []
        if selected_ids:
            raw_frames, _ = self.frame_repo.list_by_match(
                match_id, limit=len(selected_ids) + 5, event_ids=selected_ids
            )
            frames = [Frame360Public.model_validate(row) for row in raw_frames]
            shot_freeze = self.frame_repo.list_shot_freeze_frames(
                match_id, event_ids=selected_ids
            )

        possession_event_count = (
            self.event_repo.count_spatial_by_possession(match_id, target_possession)
            if target_possession is not None
            else len(selected)
        )

        return MatchClipPublic(
            mode=mode,
            label=label,
            possession=target_possession,
            trigger_event_id=anchor.id if anchor is not None else None,
            events=[EventPublic.from_row(ev, names) for ev in selected],
            frames=frames,
            shot_freeze_frames=shot_freeze,
            possession_event_count=possession_event_count,
            clip_event_count=len(selected),
            collapsed_receipt_count=collapsed_count,
        )
