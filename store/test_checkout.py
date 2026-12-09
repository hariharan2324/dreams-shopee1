from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.db import close_old_connections, connections
from django.db.models import QuerySet
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from .models import Address, CartItem, Category, Order, OrderItem, PaymentStatus, Product, ProductVariant, User


@override_settings(DEBUG=True, DEVELOPMENT_ORDER_PLACEMENT=True)
class OrderPlacementTests(TransactionTestCase):
    details = {
        "action": "place_order",
        "email": "guest@example.com",
        "phone": "98765 43210",
        "address_choice": "new",
        "full_name": "Asha Rao",
        "phone_number": "9876501234",
        "line1": "42 Bazaar Road",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "pincode": "603103",
    }

    def setUp(self):
        self.checkout = reverse("checkout")
        self.product = Product.objects.create(
            name="Linen Shirt",
            slug="linen-shirt",
            sku="LINEN",
            category=Category.objects.create(name="Shirts", slug="shirts"),
            original_price=Decimal("24.99"),
            selling_price=Decimal("19.99"),
        )
        self.variant = ProductVariant.objects.create(
            product=self.product, sku="LINEN-ONLINE", stock_quantity=15
        )

    def add(self, client, quantity=1):
        response = client.post(
            reverse("cart_add"), {"slug": self.product.slug, "quantity": quantity},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)

    def submission(self, client, **details):
        quote = client.get(self.checkout).context["quote"]
        self.assertTrue(quote)
        return self.details | {"quote": quote} | details

    def test_verified_customer_order_uses_saved_address_and_locked_prices(self):
        user = User.objects.create_user("customer@example.com", first_name="Customer", email_verified=True)
        address = Address.objects.create(
            user=user, full_name="Recipient Rao", phone_number="9876501234",
            line1="51 Market Road", city="Chennai", state="Tamil Nadu", pincode="603103",
        )
        self.client.force_login(user)
        self.add(self.client, 12)
        post = self.submission(self.client, address_choice=address.pk, subtotal="0.01", payment="paid")
        response = self.client.post(self.checkout, post, follow=True)
        order = Order.objects.get()
        self.assertContains(response, order.order_number)
        self.assertContains(response, "No payment was collected")
        self.assertEqual(order.customer, user)
        self.assertEqual(order.customer_name, "Customer")
        self.assertEqual(order.delivery_name, address.full_name)
        self.assertEqual(order.delivery_line1, address.line1)
        self.assertEqual(order.subtotal, Decimal("299.88"))
        self.assertEqual(order.discount, Decimal("60.00"))
        self.assertEqual(order.total_amount, Decimal("239.88"))
        self.assertEqual(order.shipping_charges, Decimal("0.00"))
        self.assertEqual(order.payment_status, PaymentStatus.PENDING)
        item = order.items.get()
        self.assertEqual((item.sku, item.quantity, item.unit_price), ("LINEN-ONLINE", 12, Decimal("19.99")))
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 3)
        self.assertFalse(CartItem.objects.exists())
        self.assertContains(self.client.get(reverse("account"), {"tab": "orders"}), order.order_number)

    def test_guest_access_is_session_scoped_and_accounts_are_isolated(self):
        guest = Client()
        self.add(guest)
        response = guest.post(self.checkout, self.submission(guest))
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertIsNone(order.customer)
        self.assertFalse(Address.objects.exists())
        self.assertContains(guest.get(response.url), order.order_number)
        self.assertContains(guest.get(reverse("track_order"), {"order": order.order_number}), self.product.name)

        for outsider in (Client(), self.client):
            if outsider is self.client:
                outsider.force_login(User.objects.create_user("outsider@example.com", email_verified=True))
            self.assertEqual(outsider.get(response.url).status_code, 404)
            tracking = outsider.get(reverse("track_order"), {"order": order.order_number})
            self.assertNotContains(tracking, self.details["line1"], status_code=404)

        self.add(self.client)
        account_order = self.client.post(self.checkout, self.submission(self.client))
        private_order = Order.objects.exclude(pk=order.pk).get()
        self.assertEqual(guest.get(account_order.url).status_code, 404)
        self.assertNotContains(guest.get(reverse("track_order"), {"order": private_order.order_number}),
                               self.product.name, status_code=404)
        another_customer = Client()
        another_customer.force_login(User.objects.create_user("another@example.com", email_verified=True))
        self.assertEqual(another_customer.get(account_order.url).status_code, 404)
        self.assertNotContains(another_customer.get(reverse("account"), {"tab": "orders"}),
                               private_order.order_number)

    def test_invalid_stock_price_and_address_leave_cart_intact(self):
        self.add(self.client, 2)
        post = self.submission(self.client)
        self.assertEqual(self.client.post(self.checkout, post | {"pincode": "000000"}).status_code, 400)
        self.assertEqual(self.client.post(self.checkout, post | {"email": "invalid"}).status_code, 400)
        self.assertEqual(self.client.post(self.checkout, post | {"address_choice": "1"}).status_code, 404)
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=1)
        self.assertContains(self.client.post(self.checkout, post), "Insufficient stock", status_code=409)
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=15)
        Product.objects.filter(pk=self.product.pk).update(selling_price=Decimal("21.00"))
        self.assertContains(self.client.post(self.checkout, post), "prices changed", status_code=409)
        Product.objects.filter(pk=self.product.pk).update(is_published=False)
        self.assertContains(self.client.post(self.checkout, post), "no longer available", status_code=409)
        self.assertEqual(CartItem.objects.get().quantity, 2)
        self.assertFalse(Order.objects.exists())

    def test_untracked_product_and_fractional_quantity_are_rejected(self):
        result = self.client.post(reverse("cart_add"), {"slug": self.product.slug, "quantity": 1.5},
                                  content_type="application/json")
        self.assertEqual(result.status_code, 400)
        self.variant.delete()
        self.assertEqual(self.client.post(reverse("cart_add"), {"slug": self.product.slug}).status_code, 400)
        self.assertFalse(CartItem.objects.exists())

    def test_failure_after_cart_delete_rolls_back_every_write_and_allows_retry(self):
        user = User.objects.create_user("customer@example.com", email_verified=True)
        self.client.force_login(user)
        self.add(self.client, 2)
        post = self.submission(self.client, save_address="on")
        original_delete = QuerySet.delete

        def fail_after_delete(queryset):
            result = original_delete(queryset)
            if queryset.model is CartItem:
                raise RuntimeError("simulated failure after clearing the cart")
            return result

        with patch.object(QuerySet, "delete", fail_after_delete):
            with self.assertRaisesMessage(RuntimeError, "simulated failure"):
                self.client.post(self.checkout, post)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())
        self.assertFalse(user.addresses.exists())
        self.assertEqual(CartItem.objects.get().quantity, 2)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 15)
        self.assertEqual(self.client.post(self.checkout, post).status_code, 302)
        self.assertEqual(user.addresses.count(), 1)

    def simultaneous(self, submissions):
        barrier = Barrier(len(submissions))

        def submit(cookie, data):
            close_old_connections()
            try:
                client = Client()
                client.cookies.update(cookie)
                barrier.wait(timeout=10)
                response = client.post(self.checkout, data)
                return response.status_code, response.get("Location")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(submissions)) as executor:
            attempts = [executor.submit(submit, client.cookies, data) for client, data in submissions]
            return [attempt.result(timeout=30) for attempt in attempts]

    def test_simultaneous_purchases_do_not_oversell(self):
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=1)
        clients = [Client(), Client()]
        for client in clients:
            self.add(client)
        results = self.simultaneous([(client, self.submission(client)) for client in clients])
        self.assertCountEqual([status for status, _ in results], [302, 409])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(OrderItem.objects.get().quantity, 1)
        self.assertEqual(CartItem.objects.count(), 1)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_simultaneous_duplicate_submissions_return_the_same_order(self):
        self.add(self.client, 2)
        post = self.submission(self.client)
        results = self.simultaneous([(self.client, post), (self.client, post)])
        self.assertEqual(results[0][0], 302)
        self.assertEqual(results[0], results[1])
        self.add(self.client)
        replay = self.client.post(self.checkout, post)
        self.assertEqual(replay.get("Location"), results[0][1])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(CartItem.objects.get().quantity, 1)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 13)

    def test_checkout_requires_csrf_and_development_settings(self):
        protected = Client(enforce_csrf_checks=True)
        self.assertEqual(protected.post(self.checkout, self.details).status_code, 403)
        self.add(self.client)
        post = self.submission(self.client)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.post(self.checkout, post).status_code, 403)
        self.assertFalse(Order.objects.exists())
