"""Bounded request body handling for the loopback-only editors."""


def read_body(handler, limit):
    """Read exactly one bounded body before replying and closing the socket."""
    handler.connection.settimeout(5)
    size = int(handler.headers.get("Content-Length", "0"))
    if not 0 < size <= limit:
        raise ValueError("Invalid request size")
    body = handler.rfile.read(size)
    if len(body) != size:
        raise ValueError("Incomplete request body")
    return body


def discard_body(handler, limit):
    """Discard only bounded bodies, without parsing or processing them.

    Closing a connection with unread request bytes can reset it on Windows
    before the client receives an HTTP rejection. Invalid/oversized lengths
    are never drained; a stalled local client has a socket read timeout.
    """
    try:
        read_body(handler, limit)
    except (ValueError, OSError):
        pass
