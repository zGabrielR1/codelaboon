"""Incremental byte streaming for upstream provider responses.

``requests``' ``iter_content`` with a large (or ``None``) chunk size waits
until that many bytes -- or EOF -- are available before yielding, which
buffers an entire SSE reply before any of it reaches the client.  For real
urllib3 responses we instead read with ``read1``: one socket read that
returns whatever is currently available.  The decision of how to read is
taken when :func:`stream_bytes` is called (not lazily), so callers may
snapshot an iterator, consume a prelude, and later replay it.
"""

try:  # urllib3 ships with requests.
    from urllib3.response import HTTPResponse as _Urllib3Response
except ImportError:  # pragma: no cover - requests always brings urllib3
    _Urllib3Response = None

import requests


def _fallback_iterator(response):
    """An iterator over a response/facade's own ``iter_content``."""
    for call in (lambda: response.iter_content(chunk_size=1),
                 lambda: response.iter_content(1),
                 lambda: response.iter_content()):
        try:
            return iter(call())
        except TypeError:
            continue
    return iter(response.iter_content())


def _coalesced(iterator):
    """Yield fallback chunks at line boundaries instead of per byte/part."""
    buffer = bytearray()
    for chunk in iterator:
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        if not chunk:
            continue
        buffer.extend(chunk)
        if buffer.endswith(b"\n") or len(buffer) >= 16384:
            yield bytes(buffer)
            buffer.clear()
    if buffer:
        yield bytes(buffer)


def stream_bytes(response):
    """Yield response body bytes as they arrive, never waiting for EOF.

    Real urllib3 bodies are read with a single non-filling socket read
    (``read1``) unless the upstream sent a content encoding, in which case
    ``requests``' decoding iterator is used and coalesced at line
    boundaries.  Facade responses (bridges, measured wrappers, test fakes)
    keep their own incremental ``iter_content``.
    """
    # An instance-level iter_content (e.g. an early-stream-error replay
    # installed by the gateway) takes precedence over the raw body.
    if "iter_content" in getattr(response, "__dict__", {}):
        return _coalesced(_fallback_iterator(response))
    if isinstance(response, requests.Response):
        headers = getattr(response, "headers", None)
        encoding = headers.get("Content-Encoding", "") if hasattr(headers, "get") else ""
        raw = getattr(response, "raw", None)
        # A body already read through requests (e.g. .json() during the
        # free-route prelude check) lives in its cache, not on the raw
        # socket; reading raw would only yield EOF.
        consumed = getattr(response, "_content_consumed", False) is True
        if (not consumed and isinstance(encoding, str) and encoding.lower() in ("", "identity")
                and _Urllib3Response is not None and isinstance(raw, _Urllib3Response)):

            def read_raw():
                while True:
                    chunk = raw.read1(65536)
                    if not chunk:
                        return
                    yield chunk

            return read_raw()
        return _coalesced(_fallback_iterator(response))
    # MeasuredResponse and other wrappers: their own iter_content already
    # delegates to stream_bytes on the wrapped response.
    return _coalesced(_fallback_iterator(response))


def _custom_line_iterator(response):
    """A facade/mock's own ``iter_lines`` iterator, or ``None``.

    Line-oriented consumers (the Anthropic bridge, Gemini SSE unwrapping)
    historically read through ``iter_lines``; wrappers such as
    ``MeasuredResponse`` implement it incrementally on top of
    :func:`stream_bytes`, so preferring it for non-``requests`` responses
    preserves their contract without reintroducing buffering.
    """
    lines = getattr(response, "iter_lines", None)
    if not callable(lines):
        return None
    try:
        return iter(lines(decode_unicode=True))
    except TypeError:
        pass
    try:
        return iter(lines())
    except (TypeError, AttributeError):
        return None


def _decode_line(line):
    if isinstance(line, str):
        return line.rstrip("\r")
    if isinstance(line, (bytes, bytearray)):
        return bytes(line).rstrip(b"\r").decode("utf-8", errors="replace")
    return str(line)


def iter_text_lines(response):
    """Yield decoded lines (without trailing CR/LF) as they complete."""
    if not isinstance(response, requests.Response):
        iterator = _custom_line_iterator(response)
        if iterator is not None:
            try:
                first = next(iterator)
            except (StopIteration, TypeError, AttributeError):
                pass  # an empty/auto mock line source: use the byte path
            else:
                yield _decode_line(first)
                for line in iterator:
                    yield _decode_line(line)
                return
    pending = bytearray()
    for chunk in stream_bytes(response):
        pending.extend(chunk)
        while b"\n" in pending:
            line, _, pending = pending.partition(b"\n")
            yield line.rstrip(b"\r").decode("utf-8", errors="replace")
        if len(pending) > 16 * 1024 * 1024:
            raise ValueError("Upstream stream line exceeds gateway limit")
    if pending:
        yield bytes(pending).rstrip(b"\r").decode("utf-8", errors="replace")
