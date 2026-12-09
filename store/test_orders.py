from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from .models import (
    Address,
    Category,
    Order,
    OrderItem,
    OrderStatus,
    PaymentStatus,
    Product,
    ProductVariant,
    User,
)


class OrderModelTests(TestCase):
    order_details = {
        "customer_name": "Asha Rao",
        "customer_email": "asha@example.com",
        "customer_phone": "+919876543210",
        "delivery_name": "Ravi Rao",
        "delivery_phone": "9876501234",
        "delivery_line1": "42 Bazaar Road",
        "delivery_city": "Chennai",
        "delivery_state": "Tamil Nadu",
        "delivery_pincode": "603103",
        "subtotal": Decimal("59.97"),
    }
    line_details = {
        "product_name": "Linen Shirt",
        "sku": "LINEN-M-BLUE",
        "size": "M",
        "color": "Blue",
        "quantity": 3,
        "unit_price": Decimal("19.99"),
    }

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("asha@example.com")
        cls.category = Category.objects.create(name="Shirts", slug="shirts")
        cls.product = Product.objects.create(
            name="Linen Shirt",
            slug="linen-shirt",
            sku="LINEN",
            category=cls.category,
            original_price=Decimal("24.99"),
            selling_price=Decimal("19.99"),
        )
        cls.variant = ProductVariant.objects.create(
            product=cls.product, sku="LINEN-M-BLUE", stock_quantity=12
        )

    def test_guest_and_account_orders_with_decimal_totals(self):
        guest_order = Order(**self.order_details)
        guest_order.full_clean()
        guest_order.save()
        account_order = Order.objects.create(
            **self.order_details,
            customer=self.customer,
            discount=Decimal("2.10"),
            shipping_charges=Decimal("0.25"),
            order_status=OrderStatus.CONFIRMED,
        )
        line = OrderItem(
            **self.line_details, order=account_order, product=self.product, variant=self.variant
        )
        line.full_clean()
        line.save()
        self.assertIsNone(guest_order.customer)
        self.assertNotEqual(guest_order.order_number, account_order.order_number)
        self.assertEqual(guest_order.total_amount, Decimal("59.97"))
        self.assertEqual(account_order.total_amount, Decimal("58.12"))
        self.assertEqual(account_order.order_status, OrderStatus.CONFIRMED)
        self.assertEqual(account_order.payment_status, PaymentStatus.PENDING)
        self.assertIsNotNone(account_order.created_at)
        self.assertIsNotNone(account_order.updated_at)
        self.assertEqual(self.customer.orders.get(), account_order)
        self.assertEqual(account_order.items.get(), line)
        self.assertEqual(line.line_total, Decimal("59.97"))

        OrderItem.objects.filter(pk=line.pk).update(quantity=4)
        Order.objects.filter(pk=account_order.pk).update(subtotal=Decimal("79.96"))
        line.refresh_from_db()
        account_order.refresh_from_db()
        self.assertEqual(line.line_total, Decimal("79.96"))
        self.assertEqual(account_order.total_amount, Decimal("78.11"))
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 12)

    def test_history_survives_source_changes_and_protects_ordered_catalogue(self):
        address = Address.objects.create(
            user=self.customer,
            full_name=self.order_details["delivery_name"],
            phone_number=self.order_details["delivery_phone"],
            line1=self.order_details["delivery_line1"],
            city=self.order_details["delivery_city"],
            state=self.order_details["delivery_state"],
            pincode=self.order_details["delivery_pincode"],
        )
        order = Order.objects.create(**self.order_details, customer=self.customer)
        line = OrderItem.objects.create(
            **self.line_details, order=order, product=self.product, variant=self.variant
        )
        Address.objects.filter(pk=address.pk).update(line1="99 New Road")
        Product.objects.filter(pk=self.product.pk).update(
            name="Renamed Shirt", selling_price=Decimal("23.00")
        )
        ProductVariant.objects.filter(pk=self.variant.pk).update(sku="RENAMED-SKU")
        order.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual(order.delivery_line1, "42 Bazaar Road")
        self.assertEqual(line.product_name, "Linen Shirt")
        self.assertEqual(line.unit_price, Decimal("19.99"))

        with self.assertRaises(ProtectedError):
            self.variant.delete()
        with self.assertRaises(ProtectedError):
            self.product.delete()
        self.customer.delete()
        order.refresh_from_db()
        line.refresh_from_db()
        self.assertIsNone(order.customer)
        self.assertEqual(line.product, self.product)
        self.assertEqual(line.variant, self.variant)
        for field, value in self.order_details.items():
            self.assertEqual(getattr(order, field), value)
        for field, value in self.line_details.items():
            self.assertEqual(getattr(line, field), value)
        self.assertEqual(line.line_total, Decimal("59.97"))

    def test_model_validates_contact_delivery_and_variant(self):
        order = Order(**(self.order_details | {
            "customer_email": "bad",
            "customer_phone": "12",
            "delivery_city": "",
            "delivery_pincode": "012345",
        }))
        with self.assertRaises(ValidationError) as error:
            order.full_clean()
        self.assertEqual(set(error.exception.message_dict), {
            "customer_email", "customer_phone", "delivery_city", "delivery_pincode",
        })
        order = Order.objects.create(**self.order_details)
        other_product = Product.objects.create(
            name="Cotton Shirt", slug="cotton-shirt", sku="COTTON", category=self.category,
            original_price=Decimal("24.99"), selling_price=Decimal("19.99"),
        )
        for product in (None, other_product):
            line = OrderItem(**self.line_details, order=order, product=product, variant=self.variant)
            with self.assertRaises(ValidationError) as error:
                line.full_clean()
            self.assertIn("variant", error.exception.message_dict)

    def test_database_rejects_invalid_money_status_and_quantity(self):
        order = Order.objects.create(**self.order_details)
        line = OrderItem.objects.create(**self.line_details, order=order, product=self.product)
        for changes in (
            {"subtotal": Decimal("-0.01")},
            {"discount": Decimal("-0.01")},
            {"discount": Decimal("59.98")},
            {"shipping_charges": Decimal("-0.01")},
            {"order_status": "paid"},
            {"payment_status": "shipped"},
        ):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                Order.objects.filter(pk=order.pk).update(**changes)
        for changes in ({"quantity": 0}, {"unit_price": Decimal("-0.01")}):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                OrderItem.objects.filter(pk=line.pk).update(**changes)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(**self.order_details, order_number=order.order_number)
