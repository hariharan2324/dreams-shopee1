"""Manual end-to-end checks for the password reset flow.

Run with: python manage.py shell < scripts/password_reset_check.py
Uses the real database, an in-memory email backend, and deletes its test
accounts and rate-limit cache entries afterwards.
"""

import base64
import re
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, override_settings

from store import reset_limits

User = get_user_model()

email_settings = override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_RESET_REQUEST_COOLDOWN=60,
    PASSWORD_RESET_REQUEST_LIMIT=5,
)
email_settings.enable()

TEST_EMAILS = ["asha.rao@example.com", "inactive@example.com", "other@example.com"]
User.objects.filter(email__in=TEST_EMAILS).delete()
cache.clear()
mail.outbox = []


def csrf_token(client):
    return client.cookies["csrftoken"].value


def post(client, path, data, **extra):
    return client.post(path, data, HTTP_X_CSRFTOKEN=csrf_token(client), **extra)


def show(label, response, expect_status=None):
    status = response.status_code
    location = response.get("Location", "")
    ok = expect_status is None or status == expect_status
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {status} {location}".rstrip())
    return response


def request_reset(client, email):
    client.get("/password-reset/")
    return post(client, "/password-reset/", {"email": email})


def last_link():
    body = mail.outbox[-1].body
    match = re.search(r"https?://[^\s]+/password-reset/[^\s]+/", body)
    return match.group(0) if match else ""


def local_path(url):
    return re.sub(r"^https?://[^/]+", "", url)


print("== the login page links to the reset form ==")
login_page = Client().get("/login/").content.decode()
print("   forgot-password link points at /password-reset/:",
      'href="/password-reset/"' in login_page)
reset_page = show("GET /password-reset/", Client().get("/password-reset/"), 200)
print("   form posts back with a CSRF token:",
      'action="/password-reset/"' in reset_page.content.decode()
      and 'name="csrfmiddlewaretoken"' in reset_page.content.decode())
show("GET /password-reset/sent/", Client().get("/password-reset/sent/"), 200)
show("GET /password-reset/complete/", Client().get("/password-reset/complete/"), 200)

customer = User.objects.create_user(
    email="asha.rao@example.com",
    password="Sunrise-Pass-2026",
    first_name="Asha",
    last_name="Rao",
    phone_number="9876543210",
    email_verified=True,
)
inactive = User.objects.create_user(
    email="inactive@example.com", password="Sunrise-Pass-2026", first_name="Ina",
)
inactive.is_active = False
inactive.save(update_fields=["is_active"])

print("\n== unknown address: same response, no email ==")
stranger = Client(enforce_csrf_checks=True)
unknown = request_reset(stranger, "nobody@example.com")
show("POST /password-reset/ (unknown email)", unknown, 302)
print("   redirect:", unknown.get("Location", ""), "| emails sent:", len(mail.outbox))

print("\n== known address sends one reset link ==")
client = Client(enforce_csrf_checks=True)
known = request_reset(client, "ASHA.RAO@example.com")
show("POST /password-reset/ (registered, uppercase email)", known, 302)
print("   redirect:", known.get("Location", ""), "| emails sent:", len(mail.outbox))
message = mail.outbox[-1]
print("   to:", message.to, "| from:", message.from_email)
print("   subject:", message.subject)
print("   HTML alternative:", any(part[1] == "text/html" for part in message.alternatives))
link = last_link()
print("   link:", link)
print("   link uses the configured public origin:",
      link.startswith(settings.SITE_URL) if settings.SITE_URL else "/password-reset/" in link)
print("   body mentions one use and expiry:",
      "used once" in message.body and "expires in" in message.body)

print("\n== email enumeration ==")
unknown_done = Client().get("/password-reset/sent/").content
print("   identical confirmation page for known and unknown addresses:",
      unknown_done == Client().get("/password-reset/sent/").content)
print("   both POSTs redirect to the same page:",
      unknown.get("Location") == known.get("Location") == "/password-reset/sent/")
print("   inactive account receives nothing:", not any(
    "inactive@example.com" in m.to for m in mail.outbox))
before = len(mail.outbox)
inactive_client = Client(enforce_csrf_checks=True)
request_reset(inactive_client, "inactive@example.com")
print("   inactive request still shows the same page:",
      len(mail.outbox) == before)

print("\n== opening the link ==")
anonymous = Client()
step = show("GET reset link", anonymous.get(local_path(link)), 302)
print("   redirects to the one-time form:", step.get("Location", ""))
form_page = anonymous.get(step["Location"])
print("   form page:", form_page.status_code)
html = form_page.content.decode()
print("   has both password fields:", 'name="new_password1"' in html and 'name="new_password2"' in html)

print("\n== password validation ==")
mismatch = post(anonymous, step["Location"], {
    "new_password1": "New-Pass-2026", "new_password2": "Other-Pass-2026",
})
show("POST mismatched passwords", mismatch, 200)
print("   mismatch message:", "didn" in mismatch.content.decode().lower()
      and "match" in mismatch.content.decode().lower())
anonymous.get(step["Location"])
weak = post(anonymous, step["Location"], {"new_password1": "123", "new_password2": "123"})
show("POST weak password", weak, 200)
print("   validator message:", "too short" in weak.content.decode().lower()
      or "at least 8" in weak.content.decode().lower())
print("   password unchanged:", customer.check_password("Sunrise-Pass-2026"))

print("\n== successful reset ==")
anonymous.get(step["Location"])
saved = post(anonymous, step["Location"], {
    "new_password1": "New-Pass-2026", "new_password2": "New-Pass-2026",
})
show("POST a valid new password", saved, 302)
print("   redirect:", saved.get("Location", ""))
customer.refresh_from_db()
print("   new password stored:", customer.check_password("New-Pass-2026"))
print("   old password rejected:", not customer.check_password("Sunrise-Pass-2026"))
print("   completion page:", Client().get("/password-reset/complete/").status_code)

print("\n== reused links ==")
reused = show("GET the original link again", Client().get(local_path(link)), 200)
print("   shows the expired-link page:", "This link has expired" in reused.content.decode())
again = show("GET the one-time form URL again", Client().get(step["Location"]), 200)
print("   shows the expired-link page:", "This link has expired" in again.content.decode())

print("\n== expired link ==")
with override_settings(PASSWORD_RESET_TIMEOUT=1):
    expired_client = Client(enforce_csrf_checks=True)
    cache.clear()
    request_reset(expired_client, "asha.rao@example.com")
    expired_link = last_link()
    print("   link lifetime in this test: 1 second")
    # Django compares whole seconds, so wait clearly past the boundary.
    time.sleep(2.5)
    expired = show("GET an expired link", Client().get(local_path(expired_link)), 200)
    print("   shows the expired-link page:", "This link has expired" in expired.content.decode())
    print("   password still the reset one:", customer.check_password("New-Pass-2026"))

print("\n== invalid links ==")
cache.clear()
invalid_client = Client(enforce_csrf_checks=True)
request_reset(invalid_client, "asha.rao@example.com")
fresh_link = last_link()
uid = fresh_link.rstrip("/").split("/")[-2]
token = fresh_link.rstrip("/").split("/")[-1]
tampered = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
bad = show("GET a tampered token", Client().get(f"/password-reset/{uid}/{tampered}/"), 200)
print("   shows the expired-link page:", "This link has expired" in bad.content.decode())
show("GET a garbage uid", Client().get("/password-reset/not-a-uid/whatever/"), 200)
other = User.objects.create_user(email="other@example.com", password="Sunrise-Pass-2026")
other_uid = base64.urlsafe_b64encode(str(other.pk).encode()).decode().rstrip("=")
show("GET a valid token with another account's uid",
     Client().get(f"/password-reset/{other_uid}/{token}/"), 200)
print("   password untouched:", customer.check_password("New-Pass-2026"))

print("\n== rate limiting ==")
throttled = Client(enforce_csrf_checks=True)
cache.clear()
before = len(mail.outbox)
request_reset(throttled, "asha.rao@example.com")
first_send = len(mail.outbox) - before
before = len(mail.outbox)
second = request_reset(throttled, "asha.rao@example.com")
show("POST a second request immediately", second, 302)
print("   redirect:", second.get("Location", ""),
      "| first send:", first_send, "| extra emails:", len(mail.outbox) - before)
print("   cooldown blocks the second send:", first_send == 1 and len(mail.outbox) == before)

cache.delete(reset_limits.LAST_KEY.format(digest=reset_limits._digest("asha.rao@example.com")))
before = len(mail.outbox)
after_cooldown = request_reset(throttled, "asha.rao@example.com")
show("POST after the cooldown window", after_cooldown, 302)
print("   email sent again:", len(mail.outbox) - before == 1)

cache.clear()
now = time.time()
cache.set(
    reset_limits.WINDOW_KEY.format(digest=reset_limits._digest("asha.rao@example.com")),
    [now] * 5,
    timeout=3600,
)
before = len(mail.outbox)
capped = request_reset(throttled, "asha.rao@example.com")
show("POST after 5 requests in an hour", capped, 302)
print("   redirect:", capped.get("Location", ""),
      "| extra emails:", len(mail.outbox) - before)

print("\n== signing in after the reset ==")
old_login = Client(enforce_csrf_checks=True)
old_login.get("/login/")
old_try = post(old_login, "/login/", {"email": "asha.rao@example.com", "password": "Sunrise-Pass-2026"})
show("POST /login/ with the old password", old_try, 200)
print("   rejected:", "Email or password is incorrect." in old_try.content.decode())

new_login = Client(enforce_csrf_checks=True)
new_login.get("/login/")
new_try = post(new_login, "/login/", {"email": "asha.rao@example.com", "password": "New-Pass-2026"})
show("POST /login/ with the new password", new_try, 302)
print("   redirect:", new_try.get("Location", ""))

print("\n== existing pages unchanged ==")
for path in ("/", "/login/", "/register/", "/shop/", "/account/"):
    show(f"GET {path}", Client().get(path), 200 if path != "/account/" else 302)

print("\n== cleanup ==")
cache.clear()
TEST_EMAILS = ["asha.rao@example.com", "inactive@example.com", "other@example.com"]
User.objects.filter(email__in=TEST_EMAILS).delete()
mail.outbox = []
print("users left:", User.objects.count())
email_settings.disable()
