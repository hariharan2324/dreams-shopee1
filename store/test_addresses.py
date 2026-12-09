from django.test import Client, TestCase
from django.urls import reverse

from .addresses import SESSION_KEY
from .models import Address, User


class DeliveryAddressTests(TestCase):
    address_data = {
        "label": "Home",
        "full_name": "Asha Rao",
        "phone_number": "+91 98765-43210",
        "line1": "42 Bazaar Road",
        "line2": "",
        "locality": "Main Bazaar",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "pincode": "603103",
    }

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("owner@example.com", email_verified=True)
        cls.other = User.objects.create_user("other@example.com", email_verified=True)

    def setUp(self):
        self.client.force_login(self.owner)
        self.add_url = reverse("address_add")
        self.checkout_url = reverse("checkout")
        self.addresses_url = f"{reverse('account')}?tab=addresses"

    def add(self, **changes):
        self.assertRedirects(self.client.post(self.add_url, self.address_data | changes), self.addresses_url)
        return self.owner.addresses.latest("pk")

    def test_account_add_edit_default_and_delete(self):
        self.assertContains(self.client.get(self.addresses_url), "You have no saved addresses yet.")
        self.assertContains(self.client.get(self.add_url), "Save address")
        home = self.add()
        work = self.add(label="Work", line1="18 Station Road")
        self.assertTrue(home.is_default)
        self.assertFalse(work.is_default)
        self.assertEqual(home.phone_number, "+919876543210")

        edit = reverse("address_edit", args=[home.pk])
        self.assertContains(self.client.get(edit), home.line1)
        self.assertRedirects(
            self.client.post(edit, self.address_data | {"line1": "44 Bazaar Road", "is_default": ""}),
            self.addresses_url,
        )
        home.refresh_from_db()
        self.assertEqual(home.line1, "44 Bazaar Road")
        self.assertTrue(home.is_default)
        self.assertContains(self.client.get(self.addresses_url), home.line1)

        self.assertRedirects(self.client.post(reverse("address_default", args=[work.pk])), self.addresses_url)
        self.assertEqual(self.owner.addresses.get(is_default=True), work)
        self.assertRedirects(self.client.post(reverse("address_delete", args=[work.pk])), self.addresses_url)
        self.assertEqual(self.owner.addresses.get(is_default=True), home)
        self.assertRedirects(self.client.post(reverse("address_delete", args=[home.pk])), self.addresses_url)
        self.assertFalse(self.owner.addresses.exists())

    def test_invalid_address_is_rejected_without_mutating_saved_data(self):
        original = self.add()
        bad_data = self.address_data | {
            "full_name": " ",
            "phone_number": "++9876543210",
            "line1": "x",
            "city": "",
            "state": "",
            "pincode": "012345",
        }
        for url in (self.add_url, reverse("address_edit", args=[original.pk]), self.checkout_url):
            with self.subTest(url=url):
                response = self.client.post(url, bad_data)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(set(response.context["address_form"].errors), {
                    "full_name", "phone_number", "line1", "city", "state", "pincode",
                })
        original.refresh_from_db()
        self.assertEqual(original.line1, self.address_data["line1"])
        self.assertEqual(Address.objects.count(), 1)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_address_ownership_and_write_methods(self):
        own = self.add()
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.addresses_url), own.line1)
        self.assertNotContains(self.client.get(self.checkout_url), own.line1)
        edit = reverse("address_edit", args=[own.pk])
        self.assertEqual(self.client.get(edit).status_code, 404)
        self.assertEqual(self.client.post(edit, self.address_data).status_code, 404)
        for route in ("address_delete", "address_default"):
            url = reverse(route, args=[own.pk])
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(self.client.post(url).status_code, 404)
        for choice in (own.pk, "unknown", 2**63):
            self.assertEqual(self.client.post(self.checkout_url, {"address_choice": choice}).status_code, 404)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(self.owner.addresses.get(), own)
        self.assertEqual(Client().get(self.add_url).status_code, 302)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.owner)
        self.assertEqual(protected.post(self.add_url, self.address_data).status_code, 403)
        self.assertEqual(protected.post(self.checkout_url, self.address_data).status_code, 403)

    def test_checkout_uses_default_and_retains_customer_selection(self):
        home = self.add()
        work = self.add(label="Work", line1="18 Station Road")
        response = self.client.get(self.checkout_url)
        self.assertEqual(response.context["address_choice"], str(home.pk))
        self.assertContains(response, f'value="{home.pk}" selected')
        self.assertContains(response, work.line1)

        response = self.client.post(self.checkout_url, {"address_choice": work.pk}, follow=True)
        self.assertEqual(response.context["address_choice"], str(work.pk))
        self.assertContains(response, "Delivery address confirmed.")
        self.client.post(reverse("address_delete", args=[work.pk]))
        self.assertEqual(self.client.get(self.checkout_url).context["address_choice"], str(home.pk))

    def test_checkout_can_keep_a_new_address_temporary_or_save_it(self):
        self.add()
        new_data = self.address_data | {"address_choice": "new", "line1": "30 Orchard Street"}
        response = self.client.post(self.checkout_url, new_data, follow=True)
        self.assertEqual(response.context["address_choice"], "new")
        self.assertContains(response, new_data["line1"])
        self.assertEqual(self.owner.addresses.count(), 1)
        response = self.client.post(self.checkout_url, new_data | {"save_address": "on"}, follow=True)
        saved = self.owner.addresses.get(line1=new_data["line1"])
        self.assertEqual(response.context["address_choice"], str(saved.pk))
        self.assertFalse(saved.is_default)

    def test_guest_checkout_is_validated_and_session_only(self):
        guest = Client()
        bad = guest.post(self.checkout_url, self.address_data | {"pincode": "bad", "action": "address"})
        self.assertEqual(bad.status_code, 400)
        self.assertNotIn(SESSION_KEY, guest.session)
        response = guest.post(
            self.checkout_url,
            self.address_data | {"address_choice": "new", "save_address": "on", "action": "address"},
            follow=True,
        )
        self.assertContains(response, "Delivery address confirmed.")
        self.assertContains(response, self.address_data["line1"])
        self.assertNotContains(guest.get(self.checkout_url), "Delivery address confirmed.")
        self.assertEqual(guest.session[SESSION_KEY]["type"], "temporary")
        self.assertFalse(Address.objects.exists())
        self.assertNotContains(Client().get(self.checkout_url), self.address_data["line1"])

    def test_checkout_retains_email_verification_requirement(self):
        unverified = User.objects.create_user("unverified@example.com")
        self.client.force_login(unverified)
        response = self.client.post(self.checkout_url, self.address_data | {"save_address": "on"})
        self.assertRedirects(response, f"{reverse('account')}?verification=required")
        self.assertFalse(Address.objects.exists())
