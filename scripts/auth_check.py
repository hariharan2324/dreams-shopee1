"""Manual end-to-end checks for registration, login, logout and protected pages.

Run with: python manage.py shell < scripts/auth_check.py
Uses the real database and deletes its test accounts afterwards.
"""

from django.contrib.auth import get_user_model
from django.test import Client

User = get_user_model()
TEST_EMAILS = ["asha.rao@example.com", "no-csrf@example.com"]
User.objects.filter(email__in=TEST_EMAILS).delete()


def csrf_token(client):
    return client.cookies["csrftoken"].value


def post(client, path, data, **extra):
    token = csrf_token(client)
    return client.post(path, data, HTTP_X_CSRFTOKEN=token, **extra)


def show(label, response, expect_status=None):
    status = response.status_code
    location = response.get("Location", "")
    ok = expect_status is None or status == expect_status
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {status} {location}".rstrip())
    return response


print("== pages and CSRF ==")
anon = Client(enforce_csrf_checks=True)
register_page = show("GET /register/", anon.get("/register/"), 200)
print("   csrf token in form:", 'name="csrfmiddlewaretoken"' in register_page.content.decode())
show("GET /login/", anon.get("/login/"), 200)
show("POST /register/ without CSRF token", Client(enforce_csrf_checks=True).post("/register/", {
    "first_name": "No", "last_name": "Token", "email": "no-csrf@example.com",
    "phone_number": "9876543210", "password": "Sunrise-Pass-2026", "accept_terms": "on",
}), 403)

print("\n== registration validation ==")
anon.get("/register/")
empty_page = show("invalid: empty form", post(anon, "/register/", {}), 200)
empty_html = empty_page.content.decode()
for field in ("first_name", "email", "phone_number", "password", "accept_terms"):
    print(f"   error markup for {field}:", f'id_{field}_error' in empty_html or "required" in empty_html)

anon.get("/register/")
short = post(anon, "/register/", {
    "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com",
    "phone_number": "9876543210", "password": "123", "accept_terms": "on",
})
show("invalid: weak password", short, 200)
print("   password message:", "too short" in short.content.decode().lower() or "at least 8" in short.content.decode().lower())

anon.get("/register/")
bad_phone = post(anon, "/register/", {
    "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com",
    "phone_number": "abc", "password": "Sunrise-Pass-2026", "accept_terms": "on",
})
show("invalid: bad phone", bad_phone, 200)
print("   phone message:", "valid phone number" in bad_phone.content.decode())

anon.get("/register/")
no_terms = post(anon, "/register/", {
    "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com",
    "phone_number": "9876543210", "password": "Sunrise-Pass-2026",
})
show("invalid: terms not accepted", no_terms, 200)
print("   terms message:", "accept the terms" in no_terms.content.decode())

print("\n== successful registration ==")
anon.get("/register/")
signed_up = post(anon, "/register/", {
    "first_name": "Asha", "last_name": "Rao", "email": "Asha.Rao@Example.com ",
    "phone_number": "98765 43210", "password": "Sunrise-Pass-2026", "accept_terms": "on",
})
show("POST /register/ (valid)", signed_up, 302)
customer = User.objects.filter(email="asha.rao@example.com").first()
print("   user created:", bool(customer))
if customer:
    print("   stored email:", customer.email, "| name:", customer.first_name, customer.last_name,
          "| phone:", customer.phone_number, "| verified:", customer.email_verified)
    print("   password hashed:", customer.password.split("$")[0], "| usable:", customer.check_password("Sunrise-Pass-2026"))
account_after_register = anon.get("/account/")
show("GET /account/ right after registration", account_after_register, 200)
print("   greets user:", "Hello, Asha" in account_after_register.content.decode())

print("\n== duplicate email ==")
dup_client = Client(enforce_csrf_checks=True)
dup_client.get("/register/")
dup = post(dup_client, "/register/", {
    "first_name": "Other", "last_name": "Person", "email": "ASHA.rao@example.com",
    "phone_number": "9000000000", "password": "Sunrise-Pass-2027", "accept_terms": "on",
})
show("POST /register/ with duplicate email (different case)", dup, 200)
print("   duplicate message:", "already exists" in dup.content.decode())
print("   users with that email:", User.objects.filter(email__iexact="asha.rao@example.com").count())

print("\n== logout and protected pages ==")
show("POST /logout/", post(anon, "/logout/", {}), 302)
after_logout = anon.get("/account/?tab=orders")
show("GET /account/?tab=orders while signed out", after_logout, 302)
print("   redirects to:", after_logout.get("Location", ""))
show("GET /account/ while signed out", Client().get("/account/"), 302)

print("\n== login ==")
bad = Client(enforce_csrf_checks=True)
bad.get("/login/")
wrong = post(bad, "/login/", {"email": "asha.rao@example.com", "password": "Wrong-Pass-2026"})
show("POST /login/ with wrong password", wrong, 200)
print("   message:", "Email or password is incorrect." in wrong.content.decode())

bad.get("/login/")
unknown = post(bad, "/login/", {"email": "nobody@example.com", "password": "Sunrise-Pass-2026"})
show("POST /login/ with unknown email", unknown, 200)
print("   message:", "Email or password is incorrect." in unknown.content.decode())

good = Client(enforce_csrf_checks=True)
login_page = good.get("/login/?next=/account/?tab=orders")
print("   next value kept in form:", 'name="next" value="/account/?tab=orders"' in login_page.content.decode())
signed_in = post(good, "/login/?next=/account/?tab=orders", {
    "email": "ASHA.RAO@example.com", "password": "Sunrise-Pass-2026", "next": "/account/?tab=orders",
})
show("POST /login/ (valid, uppercase email)", signed_in, 302)
print("   redirect target:", signed_in.get("Location", ""))
dashboard = good.get(signed_in["Location"])
show("GET protected account page", dashboard, 200)
print("   account page has sign-out:", 'action="/logout/"' in dashboard.content.decode())
header = good.get("/").content.decode()
print("   header links to account:", 'href="/account/"' in header, "| header has sign-out form:", 'action="/logout/"' in header)

evil = Client(enforce_csrf_checks=True)
evil.get("/login/")
redirect = post(evil, "/login/", {
    "email": "asha.rao@example.com", "password": "Sunrise-Pass-2026", "next": "https://evil.example.com/steal",
})
show("login with off-site next", redirect, 302)
print("   stays on site:", redirect.get("Location") == "/account/", "->", redirect.get("Location"))

print("\n== session behaviour ==")
expiring = Client(enforce_csrf_checks=True)
expiring.get("/login/")
post(expiring, "/login/", {"email": "asha.rao@example.com", "password": "Sunrise-Pass-2026"})
print("   session key exists:", bool(expiring.session.session_key))
print("   without 'keep me signed in' -> expires at browser close:",
      expiring.session.get_expire_at_browser_close())
print("   session cookie has no expiry date:", not expiring.cookies["sessionid"].get("expires"))

remembered = Client(enforce_csrf_checks=True)
remembered.get("/login/")
post(remembered, "/login/", {"email": "asha.rao@example.com", "password": "Sunrise-Pass-2026", "remember": "on"})
print("   with 'keep me signed in' -> expiry age:", remembered.session.get_expiry_age(),
      "seconds (two weeks = 1209600)")
print("   expires at browser close:", remembered.session.get_expire_at_browser_close())

print("   session cookie HttpOnly:", remembered.cookies["sessionid"]["httponly"])
print("   session cookie SameSite:", remembered.cookies["sessionid"]["samesite"])
show("GET /login/ while signed in", remembered.get("/login/"), 302)

print("\n== cleanup ==")
TEST_EMAILS = ["asha.rao@example.com", "no-csrf@example.com"]
User.objects.filter(email__in=TEST_EMAILS).delete()
print("users left:", User.objects.count())
