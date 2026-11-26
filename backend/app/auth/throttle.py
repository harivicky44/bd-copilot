"""Best-effort per-IP login throttle.

This is an in-process limiter for the local/single-worker application. It is
not a substitute for a shared rate-limit store in a multi-worker deployment.
Account lockout is persisted on the user row and remains the durable control.
"""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, status

from backend.app.config import settings


class LoginThrottle:
    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        window = max(1, settings.LOGIN_THROTTLE_WINDOW_SECONDS)
        limit = max(1, settings.LOGIN_THROTTLE_ATTEMPTS)
        with self._lock:
            attempts = self._attempts[key]
            while attempts and now - attempts[0] >= window:
                attempts.popleft()
            if len(attempts) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many login attempts. Try again later.",
                )
            attempts.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


login_throttle = LoginThrottle()
