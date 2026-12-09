from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .dashboard_auth import DASHBOARD_SESSION_KEY
from .models import DashboardLoginWindow, User


class DashboardTests(TestCase):
    password = "test-password-for-dashboard"
    pages = ("home", "products", "categories", "orders", "customers")

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_superuser("owner@example.com", cls.password)
        cls.customer = User.objects.create_user("customer@example.com", cls.password)
        cls.inactive = User.objects.create_user(
            "inactive@example.com", cls.password, is_staff=True, is_active=False,
        )

    def setUp(self):
        self.login_url = reverse("dashboard:login")

    def sign_in(self, client=None, **data):
        client = client if client is not None else self.client
        return client.post(self.login_url, {
            "username": self.staff.email, "password": self.password,
        } | data)

    def test_private_routes_require_dedicated_staff_sign_in(self):
        for account in (None, self.customer, self.inactive, self.staff):
            browser = Client()
            if account is not None:
                browser.force_login(account)
            for route in self.pages:
                with self.subTest(account=account, route=route):
                    url = reverse(f"dashboard:{route}")
                    response = browser.get(url)
                    self.assertRedirects(
                        response, f"{self.login_url}?next={url.replace('/', '%2F')}",
                        fetch_redirect_response=False,
                    )

    def test_login_existing_superuser_and_render_all_sections(self):
        target = reverse("dashboard:orders")
        response = self.sign_in(username=self.staff.email.upper(), next=target)
        self.assertRedirects(response, target)
        self.assertEqual(self.client.session[DASHBOARD_SESSION_KEY], str(self.staff.pk))
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        for route in self.pages:
            with self.subTest(route=route):
                page = self.client.get(reverse(f"dashboard:{route}"))
                self.assertEqual(page.status_code, 200)
                self.assertIn("no-store", page["Cache-Control"])
                self.assertContains(page, 'aria-current="page"', count=1)
                for label in ("Dashboard", "Products", "Categories", "Orders", "Customers"):
                    self.assertContains(page, label)
        self.assertEqual(self.client.get("/admin/store/product/").status_code, 404)

    def test_login_denies_invalid_customer_and_inactive_credentials(self):
        for data in (
            {"password": "incorrect"},
            {"username": self.customer.email},
            {"username": self.inactive.email},
        ):
            self.assertContains(self.sign_in(**data), "The email address or password is incorrect.")
            self.assertNotIn(SESSION_KEY, self.client.session)
            self.assertNotIn(DASHBOARD_SESSION_KEY, self.client.session)

    def test_staff_access_is_revoked_when_staff_flag_is_removed(self):
        self.sign_in()
        User.objects.filter(pk=self.staff.pk).update(is_staff=False)
        self.assertEqual(self.client.get(reverse("dashboard:products")).status_code, 302)

    def test_csrf_session_rotation_logout_and_redirect_allowlist(self):
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session["before_login"] = True
        session.save()
        original_key = session.session_key
        self.assertEqual(self.sign_in(client).status_code, 403)
        self.assertFalse(DashboardLoginWindow.objects.exists())
        client.get(self.login_url)
        signed_in = self.sign_in(
            client, csrfmiddlewaretoken=client.cookies["csrftoken"].value,
            next="https://example.com/admin/",
        )
        self.assertRedirects(signed_in, reverse("dashboard:home"))
        self.assertNotEqual(client.session.session_key, original_key)
        logout_url = reverse("dashboard:logout")
        self.assertEqual(client.get(logout_url).status_code, 405)
        self.assertEqual(client.post(logout_url).status_code, 403)
        signed_out = client.post(logout_url, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertRedirects(signed_out, self.login_url)
        self.assertNotIn(SESSION_KEY, client.session)
        self.assertNotIn(DASHBOARD_SESSION_KEY, client.session)

    def test_email_limit_applies_across_clients_and_expires(self):
        with patch("store.dashboard_auth.EMAIL_ATTEMPT_LIMIT", 2):
            for email in (self.staff.email, self.staff.email.upper()):
                self.assertEqual(self.sign_in(Client(), username=email, password="incorrect").status_code, 200)
            blocked = self.sign_in(Client(REMOTE_ADDR="192.0.2.7"))
            self.assertEqual(blocked.status_code, 429)
            self.assertGreater(int(blocked["Retry-After"]), 0)
            DashboardLoginWindow.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
            self.assertEqual(self.sign_in(Client()).status_code, 302)

    def test_ip_limit_applies_across_emails_and_ignores_forwarded_header(self):
        with patch("store.dashboard_auth.IP_ATTEMPT_LIMIT", 2):
            for index in range(2):
                self.assertEqual(self.sign_in(Client(), username=f"unknown{index}@example.com").status_code, 200)
            spoofed = Client(HTTP_X_FORWARDED_FOR="192.0.2.12")
            self.assertEqual(self.sign_in(spoofed).status_code, 429)
            self.assertEqual(self.sign_in(Client(REMOTE_ADDR="192.0.2.14")).status_code, 302)

    def test_storefront_stays_separate_and_customer_login_still_works(self):
        for route in ("/", "/shop/", "/account/", "/login/", "/track-order/"):
            response = self.client.get(route, follow=True)
            self.assertNotContains(response, 'href="/admin/')
        login_url = reverse("login")
        staff = self.client.post(login_url, {"email": self.staff.email, "password": self.password})
        self.assertContains(staff, "Email or password is incorrect.")
        customer = self.client.post(login_url, {"email": self.customer.email, "password": self.password})
        self.assertRedirects(customer, reverse("account"))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.customer.pk))
