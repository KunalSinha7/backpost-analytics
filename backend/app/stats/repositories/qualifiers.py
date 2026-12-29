"""The event qualifiers the stats jobs count (#166).

Each match-level count row is one event type, or one value of one of these
qualifiers within it. Qualifier columns are only set on events of their own
type (pass_* on passes), so the type needs no filter.
"""

from app.core.event_fields import EVENT_FLAGS, EVENT_QUALIFIERS

# Unpivots an event (alias e) into its count keys: ('', '') for the type
# total, then one (qualifier, value) per qualifier set on it. Rows whose value
# is NULL are dropped by the caller's WHERE q.value IS NOT NULL. The column
# names come from app.core.event_fields, never user input.
BREAKDOWN = "CROSS JOIN LATERAL (VALUES ('', ''), {}) AS q(qualifier, value)".format(
    ", ".join(
        [f"('{c}', e.{c})" for c in EVENT_QUALIFIERS]
        + [f"('{c}', CASE WHEN e.{c} THEN 'true' END)" for c in EVENT_FLAGS]
    )
)
