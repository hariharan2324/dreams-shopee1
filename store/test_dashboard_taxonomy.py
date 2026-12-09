from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import ProtectedError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .dashboard_auth import DASHBOARD_SESSION_KEY
from .models import Category, Color, Product, ProductVariant, Size, Subcategory, User


class DashboardTaxonomyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("taxonomy-owner@example.com", "test-taxonomy-password")
        cls.staff = User.objects.create_user("taxonomy-staff@example.com", is_staff=True)
        cls.women = Category.objects.create(name="Women", slug="women")
        cls.men = Category.objects.create(name="Men", slug="men")

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media = Path(media.name)
        settings = override_settings(MEDIA_ROOT=self.media)
        settings.enable()
        self.addCleanup(settings.disable)
        self.authorize(self.client, self.owner)

    def authorize(self, client, user):
        client.force_login(user)
        session = client.session
        session[DASHBOARD_SESSION_KEY] = str(user.pk)
        session.save()

    def route(self, kind, action=None, pk=None):
        suffix = f"_{action}" if action else ""
        return reverse(f"dashboard:{kind}{suffix}", args=[pk] if pk is not None else [])

    def image(self, name):
        buffer = BytesIO()
        Image.new("RGB", (16, 16), "teal").save(buffer, format="PNG")
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    def product(self, **fields):
        return Product.objects.create(
            category=self.women, name="Linen Shirt", slug="linen-shirt", sku="LINEN",
            original_price=Decimal("300.00"), selling_price=Decimal("250.00"),
            **fields,
        )

    def test_category_create_search_rename_replace_and_clear_homepage_photo(self):
        storefront = Client()
        original_home = storefront.get("/").content
        response = self.client.post(self.route("categories", "add"), {
            "name": "Festive Wear", "description": "Occasion clothing", "image": self.image("old.png"),
        }, follow=True)
        self.assertContains(response, "Category added.")
        category = Category.objects.get(slug="festive-wear")
        old_photo = category.image.name
        self.assertTrue((self.media / old_photo).exists())
        self.assertContains(storefront.get("/"), category.image.url)
        self.assertContains(self.client.get(self.route("categories"), {"q": "festive"}), category.name)
        edit = self.route("categories", "edit", category.pk)
        self.assertContains(self.client.get(edit), category.image.url)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(edit, {"name": "Occasion Wear", "image": self.image("new.png")}, follow=True)
        self.assertContains(response, "Category updated.")
        category.refresh_from_db()
        self.assertEqual(category.slug, "festive-wear")
        self.assertFalse((self.media / old_photo).exists())
        self.assertContains(storefront.get("/shop/"), "Occasion Wear")
        new_photo = category.image.name
        self.assertContains(storefront.get("/"), category.image.url)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(edit, {"name": category.name, "image-clear": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse((self.media / new_photo).exists())
        self.assertNotContains(storefront.get("/"), new_photo)
        self.assertIn(b"/static/store/img/category-women.webp", original_home)
        self.assertContains(storefront.get("/"), "/static/store/img/category-women.webp")

    def test_subcategories_are_optional_and_same_slug_is_scoped_by_category(self):
        add = self.route("subcategories", "add")
        for category in (self.women, self.men):
            result = self.client.post(add, {"category": category.pk, "name": "Shirts"}, follow=True)
            self.assertContains(result, "Subcategory added.")
        women_shirts = self.women.subcategories.get(slug="shirts")
        men_shirts = self.men.subcategories.get(slug="shirts")
        edit = self.route("subcategories", "edit", men_shirts.pk)
        self.assertEqual(self.client.post(edit, {"category": self.men.pk, "name": "Linen Shirts"}).status_code, 302)
        result = self.client.get(self.route("subcategories"), {"q": "Linen"})
        self.assertContains(result, "Linen Shirts")
        storefront = Client()
        self.assertContains(storefront.get("/shop/men/shirts/"), "Linen Shirts for men")
        self.assertContains(storefront.get("/shop/women/shirts/"), "Shirts for women")

        product = self.product()
        self.assertIsNone(product.subcategory)
        edit_product = self.client.get(reverse("dashboard:product_edit", args=[product.pk]))
        self.assertContains(edit_product, women_shirts.name)
        self.assertContains(edit_product, "Linen Shirts")
        self.assertEqual(Client().get("/product/linen-shirt/").status_code, 200)

    def test_manage_size_order_and_colour_swatch_updates_product_forms_and_filters(self):
        self.assertEqual(self.client.post(self.route("sizes", "add"), {"name": "Medium", "sort_order": 7}).status_code, 302)
        self.assertEqual(self.client.post(self.route("colours", "add"), {"name": "Indigo", "hex_code": "#223388"}).status_code, 302)
        size = Size.objects.get(name="Medium")
        colour = Color.objects.get(name="Indigo")
        product = self.product()
        product.sizes.add(size)
        product.colors.add(colour)
        ProductVariant.objects.create(product=product, size=size, color=colour, sku="LINEN-INDIGO", stock_quantity=5)
        self.assertEqual(self.client.post(self.route("sizes", "edit", size.pk), {"name": "Regular", "sort_order": 1}).status_code, 302)
        self.assertEqual(self.client.post(self.route("colours", "edit", colour.pk), {"name": "Blue", "hex_code": "#014880"}).status_code, 302)
        self.assertContains(self.client.get(self.route("sizes"), {"q": "regular"}), "Display order 1")
        self.assertContains(self.client.get(self.route("colours"), {"q": "#014880"}), "background-color: #014880")
        editor = self.client.get(reverse("dashboard:product_edit", args=[product.pk]))
        self.assertContains(editor, "Regular")
        self.assertContains(editor, "Blue")
        storefront = Client()
        listing = storefront.get("/shop/", {"size": "Regular", "color": "Blue"})
        self.assertContains(listing, product.name)
        self.assertContains(listing, "#014880")
        self.assertContains(storefront.get("/product/linen-shirt/"), "Regular")

    def test_unused_records_delete_and_categories_keep_their_subcategories(self):
        child = Subcategory.objects.create(category=self.women, name="Unassigned", slug="unassigned")
        size = Size.objects.create(name="Spare")
        colour = Color.objects.create(name="Spare")
        category_delete = self.route("categories", "delete", self.women.pk)
        self.assertContains(self.client.post(category_delete), "still has subcategories", status_code=409)
        for kind, label, record in (
            ("subcategories", "Subcategory", child), ("sizes", "Size", size),
            ("colours", "Colour", colour), ("categories", "Category", self.women),
        ):
            delete = self.route(kind, "delete", record.pk)
            self.assertContains(self.client.get(delete), "permanently removes")
            self.assertTrue(record.__class__.objects.filter(pk=record.pk).exists())
            result = self.client.post(delete, follow=True)
            self.assertContains(result, f"{label} deleted.")
            self.assertFalse(record.__class__.objects.filter(pk=record.pk).exists())

    def test_linked_records_cannot_be_deleted_or_subcategory_moved(self):
        sub = Subcategory.objects.create(category=self.women, name="Shirts", slug="shirts")
        product = self.product(subcategory=sub)
        size = Size.objects.create(name="M")
        colour = Color.objects.create(name="Red")
        # Even an option used only on the product, without a variant, must survive.
        product.sizes.add(size)
        product.colors.add(colour)
        for kind, record in (("categories", self.women), ("subcategories", sub), ("sizes", size), ("colours", colour)):
            self.assertContains(self.client.post(self.route(kind, "delete", record.pk)),
                                "used by existing products", status_code=409)
        for record in (size, colour):
            with self.assertRaises(ProtectedError), transaction.atomic():
                record.__class__.objects.filter(pk=record.pk).delete()
        result = self.client.post(self.route("subcategories", "edit", sub.pk), {"category": self.men.pk, "name": sub.name})
        self.assertContains(result, "cannot be moved", status_code=400)
        sub.refresh_from_db()
        self.assertEqual(sub.category_id, product.category_id)

    def test_validation_permissions_and_csrf(self):
        bad_image = SimpleUploadedFile("forged.png", b"not an image", content_type="image/png")
        self.assertContains(self.client.post(self.route("categories", "add"), {
            "name": "Holiday", "image": bad_image,
        }), "valid image", status_code=400)
        self.assertContains(self.client.post(self.route("categories", "add"), {"name": "women"}),
                            "already in use", status_code=400)
        self.assertContains(self.client.post(self.route("colours", "add"), {"name": "Blue", "hex_code": "#GGFF00"}),
                            "Use a hex colour", status_code=400)
        self.assertEqual(self.client.post(self.route("sizes", "add"), {"name": "Bad", "sort_order": -1}).status_code, 400)
        outsider = Client()
        self.assertEqual(outsider.get(self.route("categories")).status_code, 302)
        self.authorize(outsider, self.staff)
        self.assertEqual(outsider.get(self.route("categories")).status_code, 403)
        self.assertEqual(outsider.post(self.route("sizes", "add"), {"name": "Large", "sort_order": 1}).status_code, 403)
        self.assertEqual(outsider.post(self.route("categories", "delete", self.men.pk)).status_code, 403)
        protected = Client(enforce_csrf_checks=True)
        self.authorize(protected, self.owner)
        self.assertEqual(protected.post(self.route("categories", "delete", self.men.pk)).status_code, 403)
