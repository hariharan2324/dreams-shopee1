"""Rate limiting for password-reset requests.

One email per cooldown per address, and a cap per hour. Keys are hashed so the
cache never stores an email address. Callers stay silent when a request is
throttled: every request gets the same "check your email" response, so the
limits cannot be used to discover which addresses have accounts.
"""

import time
from hashlib import sha256

from django.conf import settings
from django.core.cache import cache

CLOCK = time.time  # overridable in checks

LAST_KEY = "store:reset-request:{digest}"
WINDOW_KEY = "store:reset-requests:{digest}"
WINDOW_SECONDS = 60 * 60


def _digest(email):
    return sha256(email.strip().lower().encode("utf-8")).hexdigest()


def blocked_for(email):
    """Seconds this address must wait before another email, 0 when allowed."""
    digest = _digest(email)
    now = CLOCK()

    last = cache.get(LAST_KEY.format(digest=digest))
    if last:
        remaining = settings.PASSWORD_RESET_REQUEST_COOLDOWN - (now - last)
        if remaining > 0:
            return max(1, int(remaining + 0.999))

    window = [
        stamp
        for stamp in cache.get(WINDOW_KEY.format(digest=digest), [])
        if now - stamp < WINDOW_SECONDS
    ]
    if len(window) >= settings.PASSWORD_RESET_REQUEST_LIMIT:
        return max(1, int(WINDOW_SECONDS - (now - window[0]) + 0.999))
    return 0


def note_request(email):
    """Record a request so the cooldown and hourly cap apply to the next one."""
    digest = _digest(email)
    now = CLOCK()
    cache.set(LAST_KEY.format(digest=digest), now, timeout=WINDOW_SECONDS)
    window = [
        stamp
        for stamp in cache.get(WINDOW_KEY.format(digest=digest), [])
        if now - stamp < WINDOW_SECONDS
    ]
    window.append(now)
    cache.set(WINDOW_KEY.format(digest=digest), window, timeout=WINDOW_SECONDS)
