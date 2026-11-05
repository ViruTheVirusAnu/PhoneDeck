"""Wire protocol constants (protocol version 2).

Client -> laptop (JSON):  {"type": "...", "rid": <optional request id>, ...}
Laptop -> client:         {"type": "ack", "rid": ..., "ok": true}
                          {"type": "ack", "rid": ..., "ok": false, "error": {"code": "...", "message": "..."}}
                          {"type": "pong", "rid": ...}, {"type": "state", <topic>: <value>}, {"type": "config", ...}
A message without "rid" still works (V1 style); failures then arrive as {"type": "error", "message": ...}.
"""
PROTOCOL_VERSION = 2
HEARTBEAT_INTERVAL = 10.0   # seconds between client pings
HEARTBEAT_TIMEOUT = 25.0    # silence longer than this and the connection is considered dead
CLOSE_REVOKED = 4001        # WebSocket close code: this device was unpaired
CLOSE_HEARTBEAT = 4002      # WebSocket close code: heartbeat timeout
CLOSE_BAD_DATA = 1003
CLOSE_POLICY = 1008
