from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .dashboard_auth import DASHBOARD_SESSION_KEY
from .models import Category, Color, Order, OrderItem, Product, ProductImage, ProductVariant, Size, Subcategory, User


class DashboardProductTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("shop-owner@example.com", "test-dashboard-products")
        cls.staff = User.objects.create_user("staff@example.com", is_staff=True)
        cls.category = Category.objects.create(name="Women", slug="women")
        cls.subcategory = Subcategory.objects.create(category=cls.category, name="Shirts", slug="shirts")
        cls.size = Size.objects.create(name="M")
        cls.color = Color.objects.create(name="Indigo")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.media = Path(temp.name)
        settings = override_settings(MEDIA_ROOT=self.media)
        settings.enable()
        self.addCleanup(settings.disable)
        self.authorize(self.client, self.admin)
        self.add_url = reverse("dashboard:product_add")

    def authorize(self, client, user):
        client.force_login(user)
        session = client.session
        session[DASHBOARD_SESSION_KEY] = str(user.pk)
        session.save()

    def photo(self, name, color):
        buffer = BytesIO()
        Image.new("RGB", (12, 16), color).save(buffer, format="PNG")
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    def data(self):
        return {
            "name": "Linen Shirt", "sku": "LINEN", "category": self.category.pk,
            "subcategory": self.subcategory.pk, "description": "Soft everyday linen.",
            "fabric": "Linen", "care_instructions": "Cold wash",
            "original_price": "56.00", "selling_price": "42.75",
            "sizes": [self.size.pk], "colors": [self.color.pk],
            "is_published": "on", "is_on_sale": "on", "is_new_arrival": "on",
            "images-TOTAL_FORMS": "0", "images-INITIAL_FORMS": "0",
            "variants-TOTAL_FORMS": "1", "variants-INITIAL_FORMS": "0",
            "variants-0-size": self.size.pk, "variants-0-color": self.color.pk,
            "variants-0-sku": "LINEN-M", "variants-0-stock_quantity": "12",
        }

    def add_product(self, **changes):
        response = self.client.post(self.add_url, self.data() | changes)
        if response.status_code != 302:
            self.fail(f"Product creation failed: {response.context['form'].errors}, "
                      f"{response.context['images'].errors}, {response.context['variants'].errors}, "
                      f"{response.context['variants'].non_form_errors()}")
        return Product.objects.get(sku="LINEN")

    def edit_data(self, product):
        data = self.data() | {"revision": product.updated_at.isoformat()}
        images = list(product.images.all())
        variants = list(product.variants.order_by("pk"))
        for prefix, rows in (("images", images), ("variants", variants)):
            data[f"{prefix}-TOTAL_FORMS"] = data[f"{prefix}-INITIAL_FORMS"] = str(len(rows))
            for index, row in enumerate(rows):
                data[f"{prefix}-{index}-id"] = row.pk
        for index, row in enumerate(images):
            data[f"images-{index}-alt_text"] = row.alt_text
            data[f"images-{index}-sort_order"] = row.sort_order
        for index, row in enumerate(variants):
            data[f"variants-{index}-size"] = row.size_id or ""
            data[f"variants-{index}-color"] = row.color_id or ""
            data[f"variants-{index}-sku"] = row.sku
            data[f"variants-{index}-stock_quantity"] = row.stock_quantity
            data[f"variants-{index}-revision"] = row.updated_at.isoformat()
        return data

    def test_create_filter_edit_stock_and_storefront(self):
        product = self.add_product()
        self.assertEqual(product.variants.get().stock_quantity, 12)
        self.assertEqual(product.subcategory, self.subcategory)
        self.assertEqual(product.selling_price, Decimal("42.75"))
        filtered = self.client.get(reverse("dashboard:products"), {
            "q": "LINEN-M", "status": "published", "category": self.category.pk, "collection": "sale",
        })
        self.assertContains(filtered, product.name)
        storefront = Client()
        self.assertContains(storefront.get("/sale/"), product.name)
        self.assertContains(storefront.get("/new-arrivals/"), product.name)
        self.assertContains(storefront.get(reverse("product_detail", args=[product.slug])), product.description)

        edit = reverse("dashboard:product_edit", args=[product.pk])
        response = self.client.post(edit, self.edit_data(product) | {
            "name": "Linen Shirt Updated", "selling_price": "39.50", "variants-0-stock_quantity": "2",
        }, follow=True)
        self.assertContains(response, "Product saved.")
        product.refresh_from_db()
        self.assertEqual(product.variants.get().stock_quantity, 2)
        self.assertEqual(product.selling_price, Decimal("39.50"))
        detail = storefront.get(reverse("product_detail", args=[product.slug]))
        self.assertContains(detail, product.name)
        self.assertContains(detail, "Only 2 left")
        self.assertEqual(self.client.post(edit, self.edit_data(product) | {
            "is_published": "", "selling_price": "39.50",
        }).status_code, 302)
        self.assertEqual(storefront.get(reverse("product_detail", args=[product.slug])).status_code, 404)

    def test_image_upload_reorder_remove_and_validation(self):
        product = self.add_product(**{
            "images-TOTAL_FORMS": "2",
            "images-0-image": self.photo("first.png", "red"), "images-0-alt_text": "Front",
            "images-0-sort_order": "0",
            "images-1-image": self.photo("second.png", "blue"), "images-1-alt_text": "Back",
            "images-1-sort_order": "1",
        })
        first, second = list(product.images.all())
        self.assertTrue((self.media / first.image.name).exists())
        self.assertTrue((self.media / second.image.name).exists())
        edit = reverse("dashboard:product_edit", args=[product.pk])
        self.assertContains(self.client.get(edit), first.image.url)
        response = self.client.post(edit, self.edit_data(product) | {
            "images-0-sort_order": "1", "images-1-sort_order": "0",
        })
        self.assertEqual(response.status_code, 302)
        product.refresh_from_db()
        self.assertEqual(list(product.images.values_list("alt_text", flat=True)), ["Back", "Front"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(edit, self.edit_data(product) | {"images-1-DELETE": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse((self.media / first.image.name).exists())
        self.assertTrue((self.media / second.image.name).exists())
        product.refresh_from_db()
        bad = SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")
        response = self.client.post(edit, self.edit_data(product) | {
            "images-TOTAL_FORMS": "2", "images-1-image": bad, "images-1-sort_order": "1",
        })
        self.assertContains(response, "valid image", status_code=400)
        self.assertEqual(ProductImage.objects.count(), 1)

    def test_rejects_bad_price_taxonomy_duplicate_and_stale_stock(self):
        alien = Subcategory.objects.create(
            category=Category.objects.create(name="Men", slug="men"), name="Pants", slug="pants",
        )
        response = self.client.post(self.add_url, self.data() | {
            "selling_price": "100.00", "subcategory": alien.pk, "variants-0-sku": "LINEN",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("selling_price", response.context["form"].errors)
        self.assertIn("subcategory", response.context["form"].errors)
        self.assertFalse(Product.objects.exists())

        product = self.add_product()
        stale_data = self.edit_data(product)
        ProductVariant.objects.filter(product=product).update(stock_quantity=9, updated_at=timezone.now())
        response = self.client.post(reverse("dashboard:product_edit", args=[product.pk]), stale_data)
        self.assertContains(response, "variant details changed", status_code=400)
        self.assertEqual(product.variants.get().stock_quantity, 9)

    def test_failed_image_write_rolls_back_product_and_removes_uploaded_file(self):
        save_image = ProductImage.save

        def fail_after_write(image, *args, **kwargs):
            save_image(image, *args, **kwargs)
            raise OSError("simulated storage failure")

        with patch.object(ProductImage, "save", fail_after_write):
            response = self.client.post(self.add_url, self.data() | {
                "images-TOTAL_FORMS": "1",
                "images-0-image": self.photo("front.png", "red"),
                "images-0-sort_order": "0",
            })
        self.assertContains(response, "An image could not be saved", status_code=400)
        self.assertFalse(Product.objects.exists())
        self.assertFalse(ProductVariant.objects.exists())
        self.assertFalse(ProductImage.objects.exists())
        self.assertEqual(list(self.media.rglob("*.png")), [])

    def test_archive_and_restore_to_draft_without_deleting_orders(self):
        product = self.add_product()
        variant = product.variants.get()
        order = Order.objects.create(subtotal=Decimal("42.75"))
        line = order.items.create(
            product=product, variant=variant, product_name=product.name, sku=variant.sku,
            quantity=1, unit_price=Decimal("42.75"),
        )
        edit = reverse("dashboard:product_edit", args=[product.pk])
        self.assertContains(self.client.post(edit, self.edit_data(product) | {
            "variants-0-DELETE": "on",
        }), "order history cannot be removed", status_code=400)
        archive = reverse("dashboard:product_archive", args=[product.pk])
        self.assertEqual(self.client.get(archive).status_code, 405)
        self.assertContains(self.client.post(archive, follow=True), "Product archived")
        product.refresh_from_db()
        self.assertIsNotNone(product.archived_at)
        self.assertFalse(product.is_published)
        self.assertEqual(Client().get(reverse("product_detail", args=[product.slug])).status_code, 404)
        self.assertContains(self.client.get(reverse("dashboard:products"), {"status": "archived"}), product.name)
        line.refresh_from_db()
        self.assertEqual(line.variant, variant)
        self.assertEqual(line.product, product)
        self.assertEqual(self.client.post(reverse("dashboard:product_restore", args=[product.pk])).status_code, 302)
        product.refresh_from_db()
        self.assertIsNone(product.archived_at)
        self.assertFalse(product.is_published)

    def test_permissions_csrf_and_adding_reusable_options(self):
        outsider = Client()
        self.assertEqual(outsider.get(self.add_url).status_code, 302)
        self.authorize(outsider, self.staff)
        self.assertEqual(outsider.get(reverse("dashboard:products")).status_code, 403)
        self.assertEqual(outsider.post(self.add_url, self.data()).status_code, 403)
        size_url = reverse("dashboard:product_size_add")
        color_url = reverse("dashboard:product_colour_add")
        self.assertEqual(outsider.post(size_url, {"name": "Small"}).status_code, 403)
        protected = Client(enforce_csrf_checks=True)
        self.authorize(protected, self.admin)
        self.assertEqual(protected.post(size_url, {"name": "Small"}).status_code, 403)
        self.assertEqual(self.client.post(size_url, {"name": "Small"}).json()["label"], "Small")
        self.assertEqual(self.client.post(color_url, {"name": "Fern", "hex_code": "#325734"}).json()["label"], "Fern")
        self.assertTrue(Color.objects.filter(name="Fern", hex_code="#325734").exists())
        self.assertFalse(Product.objects.exists())
