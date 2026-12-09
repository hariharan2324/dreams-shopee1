from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from . import orders
from .models import Category, Order, OrderItem, OrderStatus, PaymentStatus, Product, ProductVariant, User


@override_settings(
    DEBUG=True, DEVELOPMENT_ORDER_PLACEMENT=True,
    ORDER_CANCELLATION_STATUSES=("pending", "confirmed"),
)
class OrderCancellationTests(TransactionTestCase):
    checkout_details = {
        "action": "place_order", "email": "customer@example.com", "phone": "9876543210",
        "address_choice": "new", "full_name": "Asha Rao", "phone_number": "9876543210",
        "line1": "42 Bazaar Road", "city": "Chennai", "state": "Tamil Nadu", "pincode": "603103",
    }

    def setUp(self):
        self.user = User.objects.create_user("customer@example.com", email_verified=True)
        self.client.force_login(self.user)
        self.category = Category.objects.create(name="Shirts", slug="shirts")
        self.variant = self.make_variant("linen")

    def make_variant(self, name):
        product = Product.objects.create(
            category=self.category, name=name, slug=name, sku=name.upper(),
            original_price=Decimal("30.00"), selling_price=Decimal("25.00"),
        )
        return ProductVariant.objects.create(
            product=product, sku=f"{product.sku}-ONLINE", stock_quantity=10,
        )

    def place(self, client, *variants):
        for variant in variants:
            self.assertEqual(client.post(reverse("cart_add"), {
                "slug": variant.product.slug, "quantity": 2,
            }).status_code, 200)
        checkout = reverse("checkout")
        quote = client.get(checkout).context["quote"]
        self.assertEqual(client.post(checkout, self.checkout_details | {"quote": quote}).status_code, 302)
        return Order.objects.latest("pk")

    def cancel_url(self, order):
        return reverse("cancel_order", args=[order.order_number])

    def stock(self, variant):
        variant.refresh_from_db()
        return variant.stock_quantity

    def test_restores_each_variant_once_and_updates_order_pages(self):
        other = self.make_variant("cotton")
        untouched = self.make_variant("silk")
        order = self.place(self.client, self.variant, other)
        history = reverse("account") + "?tab=orders"
        self.assertContains(self.client.get(history), "Cancel order")
        self.assertEqual([self.stock(row) for row in (self.variant, other, untouched)], [8, 8, 10])

        response = self.client.post(self.cancel_url(order), follow=True)
        self.assertContains(response, "Cancelled")
        self.assertNotContains(response, "Cancel order")
        self.assertContains(self.client.get(history), "Cancelled")
        self.assertNotContains(self.client.get(history), "Cancel order")
        order.refresh_from_db()
        cancelled_at = order.updated_at
        self.assertEqual(order.order_status, OrderStatus.CANCELLED)
        self.assertEqual(order.payment_status, PaymentStatus.PENDING)
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(self.client.post(self.cancel_url(order)).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.updated_at, cancelled_at)
        self.assertEqual([self.stock(row) for row in (self.variant, other, untouched)], [10, 10, 10])

    def test_guest_ownership_and_post_csrf_requirements(self):
        order = self.place(self.client, self.variant)
        url = self.cancel_url(order)
        outsider = Client()
        outsider.force_login(User.objects.create_user("outsider@example.com"))
        self.assertEqual(outsider.post(url).status_code, 404)
        self.assertEqual(Client().post(url).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 405)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.user)
        self.assertEqual(protected.post(url).status_code, 403)
        self.assertEqual(self.stock(self.variant), 8)

        guest = Client()
        guest_order = self.place(guest, self.variant)
        guest_url = self.cancel_url(guest_order)
        self.assertEqual(self.client.post(guest_url).status_code, 404)
        self.assertEqual(Client().post(guest_url).status_code, 404)
        self.assertEqual(guest.post(guest_url).status_code, 302)
        self.assertEqual(self.stock(self.variant), 8)

    def test_ineligible_status_payment_policy_and_non_checkout_order(self):
        order = self.place(self.client, self.variant)
        url = self.cancel_url(order)
        for fields in (
            {"order_status": OrderStatus.SHIPPED},
            {"order_status": OrderStatus.DELIVERED},
            {"order_status": OrderStatus.PENDING, "payment_status": PaymentStatus.PAID},
            {"payment_status": PaymentStatus.REFUNDED},
        ):
            Order.objects.filter(pk=order.pk).update(**fields)
            self.assertEqual(self.client.post(url).status_code, 409)
        Order.objects.filter(pk=order.pk).update(payment_status=PaymentStatus.PENDING)
        with override_settings(ORDER_CANCELLATION_STATUSES=()):
            self.assertEqual(self.client.post(url).status_code, 409)
        with override_settings(ORDER_CANCELLATION_STATUSES=("confirmed",)):
            self.assertEqual(self.client.post(url).status_code, 409)
        Order.objects.filter(pk=order.pk).update(checkout_token=None)
        self.assertEqual(self.client.post(url).status_code, 409)
        self.assertEqual(self.stock(self.variant), 8)

    def test_deleted_variant_blocks_cancellation_without_partial_restoration(self):
        other = self.make_variant("cotton")
        order = self.place(self.client, self.variant, other)
        # Reproduce an order whose variant link was lost before deletion protection.
        OrderItem.objects.filter(order=order, variant=other).update(variant=None)
        other.delete()
        self.assertContains(self.client.post(self.cancel_url(order)), "original stock records", status_code=409)
        order.refresh_from_db()
        self.assertEqual(order.order_status, OrderStatus.PENDING)
        self.assertEqual(self.stock(self.variant), 8)

    def test_stock_restoration_rolls_back_if_order_status_save_fails(self):
        order = self.place(self.client, self.variant)
        with patch.object(Order, "save", side_effect=RuntimeError("simulated save failure")):
            with self.assertRaisesMessage(RuntimeError, "simulated save failure"):
                self.client.post(self.cancel_url(order))
        order.refresh_from_db()
        self.assertEqual(order.order_status, OrderStatus.PENDING)
        self.assertEqual(self.stock(self.variant), 8)
        self.assertEqual(self.client.post(self.cancel_url(order)).status_code, 302)
        self.assertEqual(self.stock(self.variant), 10)

    def test_status_transitions_require_permission_and_cannot_reopen_cancelled_orders(self):
        order = self.place(self.client, self.variant)
        staff = User.objects.create_superuser("staff@example.com", "temporary-test-password")
        with self.assertRaises(PermissionDenied):
            orders.transition_order_status(order.order_number, OrderStatus.SHIPPED, actor=self.user)
        with self.assertRaises(orders.OrderStatusConflict):
            orders.transition_order_status(order.order_number, OrderStatus.DELIVERED, actor=staff)
        orders.transition_order_status(order.order_number, OrderStatus.CONFIRMED, actor=staff)
        orders.transition_order_status(order.order_number, OrderStatus.CANCELLED, actor=staff)
        with self.assertRaises(orders.OrderStatusConflict):
            orders.transition_order_status(order.order_number, OrderStatus.SHIPPED, actor=staff)
        self.assertEqual(self.stock(self.variant), 10)

    def cancel_concurrently(self, *order_numbers):
        barrier = Barrier(2)

        def cancel(order_number):
            close_old_connections()
            try:
                client = Client()
                client.cookies.update(self.client.cookies)
                barrier.wait(timeout=10)
                return client.post(reverse("cancel_order", args=[order_number])).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(cancel, number) for number in order_numbers]
            self.assertEqual([future.result(timeout=30) for future in futures], [302, 302])

    def test_simultaneous_cancellation_restores_stock_once(self):
        order = self.place(self.client, self.variant)
        self.cancel_concurrently(order.order_number, order.order_number)
        order.refresh_from_db()
        self.assertEqual(order.order_status, OrderStatus.CANCELLED)
        self.assertEqual(self.stock(self.variant), 10)

    def test_concurrent_cancellations_sharing_a_variant_restore_both_orders(self):
        first = self.place(self.client, self.variant)
        second = self.place(self.client, self.variant)
        self.assertEqual(self.stock(self.variant), 6)
        self.cancel_concurrently(first.order_number, second.order_number)
        self.assertEqual(Order.objects.filter(order_status=OrderStatus.CANCELLED).count(), 2)
        self.assertEqual(self.stock(self.variant), 10)
