class TeamNotFoundError(Exception):
    pass


class MatchNotFoundError(Exception):
    pass


class TeamNotInMatchError(Exception):
    pass


class MatchStatsNotBuiltError(Exception):
    """The team played the match, but the match's stats job hasn't run."""
