"""Manual end-to-end checks for email verification.

Run with: python manage.py shell < scripts/verification_check.py
Uses the real database, an in-memory email backend, and deletes its test
accounts and rate-limit cache entries afterwards.
"""

import re
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, override_settings

from store import verification
from store.permissions import can_place_order

User = get_user_model()

# console backend (development default) has no outbox; use locmem for checks
email_settings = override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_VERIFICATION_RESEND_COOLDOWN=60,
    EMAIL_VERIFICATION_RESEND_LIMIT=5,
)
email_settings.enable()

TEST_EMAILS = [
    "asha.rao@example.com", "doomed@example.com", "changed@example.com",
    "changed.new@example.com", "unverified@example.com",
]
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


def last_link():
    """Verification link printed in the most recent email."""
    body = mail.outbox[-1].body
    match = re.search(r"https?://[^\s]+/verify-email/[^\s]+/", body)
    return match.group(0) if match else ""


def local_path(url):
    return re.sub(r"^https?://[^/]+", "", url)


print("== registration sends a verification email ==")
client = Client(enforce_csrf_checks=True)
client.get("/register/")
response = post(client, "/register/", {
    "first_name": "Asha", "last_name": "Rao", "email": "asha.rao@example.com",
    "phone_number": "9876543210", "password": "Sunrise-Pass-2026", "accept_terms": "on",
})
show("POST /register/ (valid)", response, 302)
user = User.objects.filter(email="asha.rao@example.com").first()
print("   account created:", bool(user), "| signed in:", bool(client.session.session_key))
print("   email_verified after registration:", user.email_verified)
print("   emails sent:", len(mail.outbox))
if mail.outbox:
    message = mail.outbox[0]
    print("   to:", message.to, "| from:", message.from_email)
    print("   subject:", message.subject)
    print("   has HTML alternative:", any(part[1] == "text/html" for part in message.alternatives))
    print("   link present in text and HTML:",
          "/verify-email/" in message.body,
          any("/verify-email/" in part[0] for part in message.alternatives if part[1] == "text/html"))
link = last_link()
print("   link:", link)

account_unverified = client.get("/account/")
print("   account page shows the verify banner:", "Verify your email address" in account_unverified.content.decode())

print("\n== verifying the link (signed out) ==")
anonymous = Client()
verified_page = show("GET verification link", anonymous.get(local_path(link)), 200)
user.refresh_from_db()
print("   email_verified now:", user.email_verified)
html = verified_page.content.decode()
print("   page confirms verification:", "Email verified" in html and "is now confirmed" in html)
print("   header still renders:", "Main Bazaar" in html)

print("\n== reusing the same link ==")
reused = show("GET the same link again", anonymous.get(local_path(link)), 200)
print("   page says already used:", "Already verified" in reused.content.decode())

print("\n== expired link ==")
with override_settings(EMAIL_VERIFICATION_TIMEOUT=1):
    expired_token = verification.make_token(user)
    print("   token lifetime in this test: 1 second")
    time.sleep(1.2)
    expired = show("GET an expired link", anonymous.get(f"/verify-email/{expired_token}/"), 200)
    print("   page says expired:", "This link has expired" in expired.content.decode())

print("\n== invalid tokens ==")
tampered = verification.make_token(user)
tampered = tampered[:-3] + ("aaa" if not tampered.endswith("aaa") else "bbb")
bad = show("GET a tampered token", anonymous.get(f"/verify-email/{tampered}/"), 200)
print("   page says invalid:", "This link is not valid" in bad.content.decode())
show("GET a garbage token", anonymous.get("/verify-email/not-a-real-token/"), 200)
show("GET a token signed with another salt", anonymous.get(
    "/verify-email/" + verification.signing.dumps({"pk": user.pk}, salt="other-salt", compress=True) + "/"
), 200)

doomed = User.objects.create_user(
    email="doomed@example.com", password="Sunrise-Pass-2026", first_name="Doomed",
)
doomed_token = verification.make_token(doomed)
doomed.delete()
gone = show("GET a token for a deleted account", anonymous.get(f"/verify-email/{doomed_token}/"), 200)
print("   page says invalid:", "This link is not valid" in gone.content.decode())

changed = User.objects.create_user(
    email="changed@example.com", password="Sunrise-Pass-2026", first_name="Changed",
)
changed_token = verification.make_token(changed)
changed.email = "changed.new@example.com"
changed.save(update_fields=["email"])
stale = show("GET a link sent before an email change", anonymous.get(f"/verify-email/{changed_token}/"), 200)
print("   old link rejected:", "This link is not valid" in stale.content.decode())
changed.delete()
print("   verification email not re-sent for that failure:",
      not any("changed@example.com" in message.to for message in mail.outbox))

print("\n== resend with rate limiting ==")
unverified = User.objects.create_user(
    email="unverified@example.com", password="Sunrise-Pass-2026", first_name="Una",
)
resend_client = Client(enforce_csrf_checks=True)
resend_client.force_login(unverified)
before = len(mail.outbox)
resend_client.get("/account/")
first = post(resend_client, "/verify-email/resend/", {})
show("POST resend (first time)", first, 302)
print("   redirect:", first.get("Location", ""), "| emails sent:", len(mail.outbox) - before)
before = len(mail.outbox)
second = post(resend_client, "/verify-email/resend/", {})
show("POST resend (immediately again)", second, 302)
print("   redirect:", second.get("Location", ""), "| extra emails:", len(mail.outbox) - before)
print("   cooldown reported:", "verification=limited" in second.get("Location", ""))
account_limited = resend_client.get(second["Location"])
print("   account page shows the wait message:",
      "before requesting another email" in account_limited.content.decode())
print("   resend button disabled while waiting:",
      "Resend in " in account_limited.content.decode() and "disabled" in account_limited.content.decode())

print("\n   hourly limit of 5 sends:")
cache.delete(verification.LAST_RESEND_KEY.format(pk=unverified.pk))
now = time.time()
cache.set(verification.RESEND_WINDOW_KEY.format(pk=unverified.pk), [now] * 5, timeout=3600)
before = len(mail.outbox)
capped = post(resend_client, "/verify-email/resend/", {})
show("POST resend after 5 sends in an hour", capped, 302)
print("   redirect:", capped.get("Location", ""), "| extra emails:", len(mail.outbox) - before)

print("\n   after the window clears:")
cache.clear()
third = post(resend_client, "/verify-email/resend/", {})
show("POST resend with a clear window", third, 302)
print("   redirect:", third.get("Location", ""), "| emails sent:", len(mail.outbox) - before)

print("\n== resend edge cases ==")
unverified.refresh_from_db()
resend_client.get("/account/")
missing_csrf = Client(enforce_csrf_checks=True)
missing_csrf.force_login(unverified)
show("POST resend without a CSRF token", missing_csrf.post("/verify-email/resend/", {}), 403)
show("GET resend (POST only)", resend_client.get("/verify-email/resend/"), 405)
show("POST resend while signed out", Client().post("/verify-email/resend/", {}), 302)
print("   signed-out redirect:", Client().post("/verify-email/resend/", {}).get("Location", ""))

unverified.email_verified = True
unverified.save(update_fields=["email_verified"])
before = len(mail.outbox)
already = post(resend_client, "/verify-email/resend/", {})
show("POST resend for a verified account", already, 302)
print("   redirect:", already.get("Location", ""), "| extra emails:", len(mail.outbox) - before)

print("\n== unverified customers cannot place orders ==")
unverified.email_verified = False
unverified.save(update_fields=["email_verified"])
resend_client.force_login(unverified)
blocked = show("GET /checkout/ while unverified", resend_client.get("/checkout/"), 302)
print("   redirect:", blocked.get("Location", ""))
print("   account page explains why:",
      "before you place an order" in resend_client.get(blocked["Location"]).content.decode())

verified = Client()
verified.force_login(user)
show("GET /checkout/ once verified", verified.get("/checkout/"), 200)
show("GET /checkout/ as a guest", Client().get("/checkout/"), 200)
print("   can_place_order(verified):", can_place_order(user))
print("   can_place_order(unverified):", can_place_order(unverified))

print("\n== verified account page ==")
account_verified = verified.get("/account/").content.decode()
print("   banner hidden:", "Verify your email address" not in account_verified)
print("   account still greets the customer:", "Hello, Asha" in account_verified)

print("\n== design and existing pages unchanged ==")
for path in ("/", "/shop/", "/register/", "/login/", "/cart/", "/wishlist/"):
    show(f"GET {path}", Client().get(path), 200)
register_page = Client().get("/register/").content.decode()
print("   register page keeps its markup:", 'action="/register/"' in register_page
      and "Create account" in register_page)

print("\n== cleanup ==")
cache.clear()
TEST_EMAILS = [
    "asha.rao@example.com", "doomed@example.com", "changed@example.com",
    "changed.new@example.com", "unverified@example.com",
]
User.objects.filter(email__in=TEST_EMAILS).delete()
mail.outbox = []
print("users left:", User.objects.count())
email_settings.disable()
