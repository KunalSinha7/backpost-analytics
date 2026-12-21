import uuid

# Fixed forever: changing it changes every id a transform writes.
_NAMESPACE = uuid.UUID("9b709b31-79b1-41ca-859b-6bea4d3b9099")


def stable_id(source_key: str, table: str, *natural_key: object) -> uuid.UUID:
    """The uuid5 of a row's natural key, built from provider ids (#130).

    Reprocessing a match, or rebuilding into an empty database, recreates the
    same ids, so links to them (event links, frontend keys) survive.
    """
    return uuid.uuid5(_NAMESPACE, ":".join([source_key, table, *map(str, natural_key)]))
