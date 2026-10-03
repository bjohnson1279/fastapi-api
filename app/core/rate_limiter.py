from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import os

redis_url = os.getenv("REDIS_URL", "redis://redis_password@localhost:6379")
# Slowapi supports passing a redis URL if configured properly or using the default memory fallback
# Since we want a redis backend we can pass storage_uri
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["100 per 15 minutes"],
    storage_uri=redis_url,
    headers_enabled=True,
    strategy="fixed-window"
)
