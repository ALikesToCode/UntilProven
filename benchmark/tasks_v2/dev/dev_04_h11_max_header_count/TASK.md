# Configurable `max_header_count` Enforcement Across Wire Readers and Cycles

Add an optional `max_header_count` limit to `h11.Connection` and enforce it across wire header blocks in `h11/_connection.py`, `h11/_readers.py`, and `h11/_headers.py`.

## Rules

1. **Constructor parameter**: Add optional parameter `max_header_count: Optional[int] = None` to `Connection.__init__(self, our_role, max_incomplete_event_size=DEFAULT_MAX_INCOMPLETE_EVENT_SIZE, max_header_count=None)`. The default `None` disables the limit for backward compatibility.
2. **Constructor validation**: When `max_header_count` is not `None`, it must be an `int` (not a `bool`) with value `>= 1`. Any other value (including `0`, negative integers, `True`, `False`, floats, or strings) must raise `ValueError`.
3. **Covered incoming header blocks**: When `max_header_count` is set, enforce it on every incoming wire header block parsed by `Connection.next_event()`:
   - Client `Request` headers received by a `SERVER` connection.
   - Server `Response` headers received by a `CLIENT` connection (in `IDLE` or `SEND_RESPONSE`).
   - Server `1xx` `InformationalResponse` headers received by a `CLIENT` connection.
   - Chunked transfer-encoding `EndOfMessage` trailer headers received by either `CLIENT` or `SERVER`.
   Outgoing events passed to `Connection.send(...)` are not restricted by `max_header_count`.
4. **Pre-deduplication counting**: Count decoded wire header fields (each field produced after obsolete line-folding, prior to `normalize_and_validate` deduplication). Duplicate identical `Content-Length` wire lines count as separate header fields against `max_header_count` even though `normalize_and_validate` later collapses them into one entry in `event.headers`.
5. **Exact boundary and per-block independence**: A header block containing `<= max_header_count` header fields succeeds; a block containing `max_header_count + 1` or more fields fails. Each header block is counted independently: a request with `N` headers and chunked trailers with `N` headers both succeed when `max_header_count=N`, and a `100 Continue` with `N` headers followed by a `200 OK` with `N` headers both succeed when `max_header_count=N`.
6. **Error status and state transition**: When a header block exceeds `max_header_count`, `Connection.next_event()` must raise `RemoteProtocolError` with `error_status_hint == 431` and transition `their_state` to `ERROR`.
7. **Keep-alive cycle persistence**: Enforcement must persist across keep-alive cycles after `Connection.start_next_cycle()` resets the connection for the next request/response cycle.
8. **Direct reader compatibility**: Existing direct calls to `READERS[(role, state)](buf)` and `ChunkedReader()` without extra arguments must continue to work unchanged (defaulting to unlimited).

## Verification

Run the visible test suite offline with:

```bash
PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q
```
