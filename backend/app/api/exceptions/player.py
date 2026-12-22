class PlayerNotFoundError(Exception):
    pass


class MatchNotFoundError(Exception):
    pass


class NotInLineupError(Exception):
    pass


class MatchStatsNotBuiltError(Exception):
    """The player is in the lineup, but the match's stats job hasn't run."""
