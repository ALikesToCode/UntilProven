# Graceful Keep-Alive Drain via `Connection.disable_keep_alive()`

Add a public `disable_keep_alive()` method to `h11.Connection` in `h11/_connection.py` (coordinating with `h11/_state.py`) so callers can mark a connection non-reusable without aborting the current request/response cycle.

## Rules

1. **Method signature and return value**: Add `Connection.disable_keep_alive(self) -> None`. On success, it returns `None`.
2. **Invalid terminal states**: If `self.our_state` is `ERROR`, `CLOSED`, or `SWITCHED_PROTOCOL`, or if `self.their_state` is `SWITCHED_PROTOCOL`, raise `LocalProtocolError` without modifying connection states, keep-alive state, or internal reader/writer objects.
3. **State-machine and I/O synchronization**: In all other states (including `IDLE`, `SEND_RESPONSE`, `SEND_BODY`, `DONE`, `MUST_CLOSE`, and `MIGHT_SWITCH_PROTOCOL`), mark the connection non-reusable (`keep_alive = False`), trigger all resulting state-machine transitions, and synchronize reader/writer objects via `_respond_to_state_changes`. Calling `disable_keep_alive()` multiple times in valid states is idempotent.
4. **Immediate `DONE` to `MUST_CLOSE` transition**: If either role (`CLIENT` or `SERVER`) is already in `DONE` and not held in `MIGHT_SWITCH_PROTOCOL` by a pending switch proposal, that role immediately transitions to `MUST_CLOSE`. When both roles are `DONE`, `states` immediately becomes `{CLIENT: MUST_CLOSE, SERVER: MUST_CLOSE}`, `start_next_cycle()` raises `LocalProtocolError`, and any unread pipelined bytes in the receive buffer cause `next_event()` to raise `RemoteProtocolError` instead of returning `PAUSED`.
5. **Protocol-switch priority**: If `CLIENT` has a pending `Upgrade` or `CONNECT` switch proposal, `MIGHT_SWITCH_PROTOCOL` retains priority over `MUST_CLOSE`: calling `disable_keep_alive()` leaves `CLIENT` in `MIGHT_SWITCH_PROTOCOL`. If the server accepts the switch (`101` for `Upgrade` or `2xx` for `CONNECT`), both roles transition to `SWITCHED_PROTOCOL`. If the server declines the switch (non-`101` `Response` for `Upgrade` or non-`2xx` `Response` for `CONNECT`), both roles end in `MUST_CLOSE` and cannot reuse the connection.
6. **Server response header behavior**: If a `SERVER` connection calls `disable_keep_alive()` before sending its `Response`, sending the `Response` emits `Connection: close` on the wire and removes any `keep-alive` token from the `Connection` header.
7. **Client request behavior**: Calling `disable_keep_alive()` on a `CLIENT` connection does not modify outgoing `Request` headers; it marks the connection non-reusable so that once the request/response cycle finishes without a protocol switch, both roles transition to `MUST_CLOSE` and `start_next_cycle()` raises `LocalProtocolError`.

## Verification

Run the visible test suite offline with:

```bash
PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q
```
