"""Rate limiting simple en memoire (token bucket par IP).

Pour la prod reelle : utiliser Redis + slowapi/aiolimiter pour multi-worker.
Ici : sliding window en memoire, suffisant pour test / mono-worker.
"""

import time
from collections import defaultdict, deque
from fastapi import Request, HTTPException, status


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.hits: defaultdict[str, deque] = defaultdict(deque)

    def _client_key(self, request: Request) -> str:
        if request.client:
            return request.client.host
        return "unknown"

    def check(self, request: Request) -> None:
        key = self._client_key(request)
        now = time.time()
        q = self.hits[key]
        while q and q[0] < now - self.window_seconds:
            q.popleft()
        if len(q) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit : {self.max_requests} requetes / {self.window_seconds}s depassees.",
                headers={"Retry-After": str(self.window_seconds)},
            )
        q.append(now)


default_limiter = RateLimiter(max_requests=60, window_seconds=60)
write_limiter = RateLimiter(max_requests=20, window_seconds=60)
webhook_limiter = RateLimiter(max_requests=120, window_seconds=60)
