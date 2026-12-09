"""Authorization and shared login throttling for the shop dashboard."""

from datetime import timedelta
from functools import wraps
from math import ceil
from urllib.parse import urlencode

from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import DashboardLoginWindow


DASHBOARD_SESSION_KEY = "dashboard_staff_id"
LOGIN_WINDOW_SECONDS = 600
EMAIL_ATTEMPT_LIMIT = 5
IP_ATTEMPT_LIMIT = 25


def staff_allowed(user):
    return user.is_authenticated and user.is_active and user.is_staff


def dashboard_authorized(request):
    return (
        staff_allowed(request.user)
        and request.session.get(DASHBOARD_SESSION_KEY) == str(request.user.pk)
    )


def dashboard_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not dashboard_authorized(request):
            query = urlencode({"next": request.path})
            return redirect(f"{reverse('dashboard:login')}?{query}")
        return view(request, *args, **kwargs)
    return wrapped


def _lock_window(scope, value, now, expires):
    key = salted_hmac("store.dashboard.login", f"{scope}:{value}", algorithm="sha256").hexdigest()
    window, _ = DashboardLoginWindow.objects.select_for_update().get_or_create(
        key=key, defaults={"expires_at": expires}
    )
    if window.expires_at <= now:
        window.attempts = 0
        window.expires_at = expires
    return window


@transaction.atomic
def _reserve_attempt(email, ip):
    now = timezone.now()
    expires = now + timedelta(seconds=LOGIN_WINDOW_SECONDS)
    ip_window = _lock_window("ip", ip, now, expires)
    if ip_window.attempts >= IP_ATTEMPT_LIMIT:
        return ceil((ip_window.expires_at - now).total_seconds())

    email_window = _lock_window("email", email, now, expires)
    if email_window.attempts >= EMAIL_ATTEMPT_LIMIT:
        return ceil((email_window.expires_at - now).total_seconds())

    for window in (ip_window, email_window):
        window.attempts += 1
        window.save(update_fields=["attempts", "expires_at"])
    return 0


def login_retry_after(request):
    """Reserve an attempt before checking the password, returning any wait."""
    if cache.add("store:dashboard-login-cleanup", True, LOGIN_WINDOW_SECONDS):
        DashboardLoginWindow.objects.filter(expires_at__lte=timezone.now()).delete()
    email = request.POST.get("username", "").strip().lower()[:254]
    return _reserve_attempt(email, request.META.get("REMOTE_ADDR", "unknown"))
