"""Email verification: signed expiring links, the verification email and resend limits.

Links are signed with Django's ``TimestampSigner`` (via ``django.core.signing``),
so they cannot be forged and expire after ``settings.EMAIL_VERIFICATION_TIMEOUT``
seconds. The signature also covers the account's email address and password hash,
so changing either retires any link that was already sent.
"""

import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

from . import data

User = get_user_model()

SALT = "store.email-verification"
CLOCK = time.time  # overridable in checks

LAST_RESEND_KEY = "store:verify-resend:last:{pk}"
RESEND_WINDOW_KEY = "store:verify-resend:window:{pk}"
RESEND_WINDOW_SECONDS = 60 * 60


def _fingerprint(user):
    """Tie a link to the current password hash, so a password change voids it."""
    return user.password.rsplit("$", 1)[-1]


def make_token(user):
    """Signed token for this account's email-verification link."""
    payload = {"pk": user.pk, "email": user.email, "fp": _fingerprint(user)}
    return signing.dumps(payload, salt=SALT, compress=True)


def read_token(token, max_age=None):
    """Read a verification token.

    Returns ``("valid", user)``, ``("expired", None)`` or ``("invalid", None)``.
    ``max_age`` overrides the configured lifetime (used by the checks).
    """
    if max_age is None:
        max_age = settings.EMAIL_VERIFICATION_TIMEOUT
    try:
        payload = signing.loads(token, salt=SALT, max_age=max_age)
    except signing.SignatureExpired:
        return "expired", None
    except signing.BadSignature:
        return "invalid", None

    user = User.objects.filter(pk=payload.get("pk")).first()
    if user is None:
        return "invalid", None
    if payload.get("email") != user.email or payload.get("fp") != _fingerprint(user):
        return "invalid", None
    return "valid", user


def expiry_label(seconds=None):
    """Human wording for the link lifetime, e.g. ``3 days`` or ``90 minutes``."""
    seconds = settings.EMAIL_VERIFICATION_TIMEOUT if seconds is None else seconds
    if seconds % 86400 == 0:
        days = seconds // 86400
        return "1 day" if days == 1 else f"{days} days"
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return "1 hour" if hours == 1 else f"{hours} hours"
    minutes = max(1, round(seconds / 60))
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


def build_url(user, request):
    """Absolute verification URL for ``user``, on ``SITE_URL`` when configured."""
    token = make_token(user)
    path = reverse("verify_email", kwargs={"token": token})
    if settings.SITE_URL:
        return f"{settings.SITE_URL}{path}"
    return request.build_absolute_uri(path)


def send_verification_email(user, request):
    """Send (or resend) the verification email and return the message id."""
    url = build_url(user, request)
    context = {
        "user": user,
        "store": data.STORE,
        "verification_url": url,
        "expires_in": expiry_label(),
    }
    subject = f"Verify your email address · {data.STORE['name']}"
    text_body = render_to_string("store/emails/verify_email.txt", context, request=request)
    html_body = render_to_string("store/emails/verify_email.html", context, request=request)

    message = EmailMultiAlternatives(
        subject,
        text_body,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )
    message.attach_alternative(html_body, "text/html")
    return message.send()


def resend_blocked_for(user):
    """Seconds this account must wait before another verification email, 0 if allowed."""
    now = CLOCK()

    last = cache.get(LAST_RESEND_KEY.format(pk=user.pk))
    if last:
        remaining = settings.EMAIL_VERIFICATION_RESEND_COOLDOWN - (now - last)
        if remaining > 0:
            return max(1, int(remaining + 0.999))

    window = [stamp for stamp in cache.get(RESEND_WINDOW_KEY.format(pk=user.pk), []) if now - stamp < RESEND_WINDOW_SECONDS]
    if len(window) >= settings.EMAIL_VERIFICATION_RESEND_LIMIT:
        return max(1, int(RESEND_WINDOW_SECONDS - (now - window[0]) + 0.999))
    return 0


def note_verification_sent(user):
    """Record a send so the cooldown and hourly limit apply to the next request."""
    now = CLOCK()
    cache.set(LAST_RESEND_KEY.format(pk=user.pk), now, timeout=RESEND_WINDOW_SECONDS)
    window = [
        stamp
        for stamp in cache.get(RESEND_WINDOW_KEY.format(pk=user.pk), [])
        if now - stamp < RESEND_WINDOW_SECONDS
    ]
    window.append(now)
    cache.set(RESEND_WINDOW_KEY.format(pk=user.pk), window, timeout=RESEND_WINDOW_SECONDS)
