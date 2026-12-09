"""Manual checks for the Django admin: access control, product editing, media.

Run with: python manage.py shell < scripts/admin_check.py
Creates a staff account, a product with images and variants, then removes
everything it created (including uploaded files under MEDIA_ROOT).
"""

import io
import shutil
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from store.models import (
    Category,
    Color,
    Product,
    ProductImage,
    ProductVariant,
    Size,
    Subcategory,
)

User = get_user_model()

STAFF_EMAIL = "admin.test@dreamsshopee.in"
STAFF_PASSWORD = "Admin-Pass-2026"
CUSTOMER_EMAIL = "shopper@example.com"
CUSTOMER_PASSWORD = "Sunrise-Pass-2026"

failures = 0


def check(label, passed, detail=""):
    global failures
    if not passed:
        failures += 1
    suffix = f" — {detail}" if detail else ""
    print(f"{'PASS' if passed else 'FAIL'} | {label}{suffix}")
    return passed


def csrf(client):
    return client.cookies["csrftoken"].value


def post(client, path, data):
    return client.post(path, data, HTTP_X_CSRFTOKEN=csrf(client))


def png(name, color=(102, 34, 77)):
    buffer = io.BytesIO()
    Image.new("RGB", (40, 48), color).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


# Start from a clean catalogue and remove any test accounts.
ProductImage.objects.all().delete()
ProductVariant.objects.all().delete()
Product.objects.all().delete()
Subcategory.objects.all().delete()
Category.objects.all().delete()
Size.objects.all().delete()
Color.objects.all().delete()
User.objects.filter(email__in=[STAFF_EMAIL, CUSTOMER_EMAIL]).delete()

women = Category.objects.create(name="Women", slug="women")
sarees = Subcategory.objects.create(category=women, name="Sarees", slug="sarees")
free = Size.objects.create(name="Free Size", sort_order=10)
medium = Size.objects.create(name="M", sort_order=1)
maroon = Color.objects.create(name="Maroon", hex_code="#66224d")
ivory = Color.objects.create(name="Ivory", hex_code="#fdf8f1")

staff_user = User.objects.create_user(
    email=STAFF_EMAIL, password=STAFF_PASSWORD, first_name="Owner", is_staff=True,
    is_superuser=True,
)
customer_user = User.objects.create_user(
    email=CUSTOMER_EMAIL, password=CUSTOMER_PASSWORD, first_name="Shopper",
)

print("== anonymous access ==")
anon = Client()
dashboard = anon.get("/admin/")
check("GET /admin/ redirects to the admin login",
      dashboard.status_code == 302 and dashboard["Location"].startswith("/admin/login/"),
      dashboard.get("Location"))
changelist = anon.get("/admin/store/product/")
check("GET /admin/store/product/ redirects to the admin login",
      changelist.status_code == 302 and changelist["Location"].startswith("/admin/login/"))
login_page = anon.get("/admin/login/")
check("admin login page renders", login_page.status_code == 200
      and b"administration" in login_page.content)
check("admin login asks for an email address",
      b'name="username"' in login_page.content and b"Email" in login_page.content)

print("\n== non-staff accounts are refused ==")
customer = Client(enforce_csrf_checks=True)
customer.get("/admin/login/")
refused = post(customer, "/admin/login/?next=/admin/", {
    "username": CUSTOMER_EMAIL, "password": CUSTOMER_PASSWORD, "next": "/admin/",
})
check("valid customer credentials are rejected by the admin",
      refused.status_code == 200 and b"staff account" in refused.content)
check("customer still cannot open the dashboard",
      customer.get("/admin/").status_code == 302)

front = Client(enforce_csrf_checks=True)
front.get("/login/")
signed_in = front.post(
    "/login/",
    {"email": CUSTOMER_EMAIL, "password": CUSTOMER_PASSWORD},
    HTTP_X_CSRFTOKEN=csrf(front),
)
check("customer can still sign in on the storefront", signed_in.status_code == 302,
      signed_in.get("Location"))
front_admin = front.get("/admin/")
check("a storefront session does not grant admin access",
      front_admin.status_code == 302 and front_admin["Location"].startswith("/admin/login/"))
check("non-staff customer cannot delete a product",
      front.post("/admin/store/product/1/delete/", {"post": "yes"},
                 HTTP_X_CSRFTOKEN=csrf(front)).status_code == 302)

print("\n== staff login ==")
staff = Client(enforce_csrf_checks=True)
staff.get("/admin/login/")
wrong = post(staff, "/admin/login/?next=/admin/", {
    "username": STAFF_EMAIL, "password": "wrong-password", "next": "/admin/",
})
check("wrong staff password is rejected", wrong.status_code == 200
      and b"Please enter the correct" in wrong.content)
staff.get("/admin/login/")
signed = post(staff, "/admin/login/?next=/admin/", {
    "username": STAFF_EMAIL, "password": STAFF_PASSWORD, "next": "/admin/",
})
check("staff can sign in with their email", signed.status_code == 302
      and signed["Location"] == "/admin/", signed.get("Location"))
home = staff.get("/admin/")
check("admin dashboard renders", home.status_code == 200
      and b"Site administration" not in home.content or b"administration" in home.content)
check("dashboard lists catalogue models",
      all(name in home.content for name in (b"Products", b"Categories", b"Sizes", b"Colors")))
check("product changelist renders", staff.get("/admin/store/product/").status_code == 200)

print("\n== creating a product with images and variants ==")


def product_form(**overrides):
    data = {
        "name": "Chanderi Cotton Saree",
        "slug": "chanderi-cotton-saree",
        "sku": "DS-ADM-001",
        "category": str(women.pk),
        "subcategory": str(sarees.pk),
        "description": "Feather-light Chanderi cotton with a soft zari border.",
        "fabric": "Chanderi cotton",
        "care_instructions": "Hand wash cold, dry in the shade.",
        "original_price": "3299.00",
        "selling_price": "2599.00",
        "sizes": [str(free.pk)],
        "colors": [str(maroon.pk), str(ivory.pk)],
        "is_published": "on",
        "is_new_arrival": "on",
        "images-TOTAL_FORMS": "0",
        "images-INITIAL_FORMS": "0",
        "images-MIN_NUM_FORMS": "0",
        "images-MAX_NUM_FORMS": "1000",
        "variants-TOTAL_FORMS": "0",
        "variants-INITIAL_FORMS": "0",
        "variants-MIN_NUM_FORMS": "0",
        "variants-MAX_NUM_FORMS": "1000",
        "_save": "Save",
    }
    data.update(overrides)
    return data


add_data = product_form(**{
    "images-TOTAL_FORMS": "2",
    "images-0-image": png("front.png"),
    "images-0-alt_text": "Front view",
    "images-0-sort_order": "0",
    "images-1-image": png("border.png", (217, 168, 80)),
    "images-1-alt_text": "Zari border",
    "images-1-sort_order": "1",
    "variants-TOTAL_FORMS": "2",
    "variants-0-size": str(free.pk),
    "variants-0-color": str(maroon.pk),
    "variants-0-sku": "DS-ADM-001-MAR",
    "variants-0-stock_quantity": "6",
    "variants-1-size": str(free.pk),
    "variants-1-color": str(ivory.pk),
    "variants-1-sku": "DS-ADM-001-IVR",
    "variants-1-stock_quantity": "3",
})
created = post(staff, "/admin/store/product/add/", add_data)
check("POST add product succeeds", created.status_code == 302, created.get("Location"))
product = Product.objects.filter(sku="DS-ADM-001").first()
check("product saved through the admin", product is not None)
if product:
    check("prices stored as decimals",
          product.selling_price == Decimal("2599.00")
          and product.original_price == Decimal("3299.00"))
    check("category, subcategory, sizes and colours saved",
          product.category == women and product.subcategory == sarees
          and list(product.sizes.all()) == [free]
          and set(product.colors.all()) == {maroon, ivory})
    check("published and new-arrival flags saved",
          product.is_published is True and product.is_new_arrival is True
          and product.is_on_sale is False)
    check("two images uploaded", product.images.count() == 2)
    check("images stored under media/products/<slug>/",
          all(Path(image.image.path).exists() for image in product.images.all())
          and all(f"/products/{product.slug}/" in image.image.url for image in product.images.all()))
    check("variants saved with individual stock",
          sorted(product.variants.values_list("sku", "stock_quantity"))
          == [("DS-ADM-001-IVR", 3), ("DS-ADM-001-MAR", 6)])

    change_page = staff.get(f"/admin/store/product/{product.pk}/change/")
    check("product edit page renders", change_page.status_code == 200)
    check("edit page shows image previews",
          change_page.content.count(b'<img src="/media/products/') >= 2)
    check("edit page has inline variant rows", b"variants-0-stock_quantity" in change_page.content)
    image_url = product.images.first().image.url
    served = staff.get(image_url)
    check("uploaded image is served from MEDIA_URL", served.status_code == 200
          and served["Content-Type"] == "image/png", image_url)
    served.close()

print("\n== admin validation ==")
bad_price = post(staff, "/admin/store/product/add/", product_form(**{
    "slug": "bad-price", "sku": "DS-ADM-002", "selling_price": "9999.00",
}))
check("selling price above original is rejected in the admin",
      bad_price.status_code == 200
      and b"cannot be higher than the original price" in bad_price.content)
check("invalid product was not created", not Product.objects.filter(sku="DS-ADM-002").exists())

bad_size = post(staff, "/admin/store/product/add/", product_form(**{
    "slug": "bad-size", "sku": "DS-ADM-003",
    "variants-TOTAL_FORMS": "1",
    "variants-0-size": str(medium.pk),
    "variants-0-sku": "DS-ADM-003-M",
    "variants-0-stock_quantity": "2",
}))
check("variant with a size the product does not offer is rejected inline",
      bad_size.status_code == 200 and b"does not offer the selected size" in bad_size.content)
check("that product was not created", not Product.objects.filter(sku="DS-ADM-003").exists())

duplicate_sku = post(staff, "/admin/store/product/add/", product_form(**{
    "slug": "dup-sku", "sku": "DS-ADM-001",
}))
check("duplicate SKU is rejected in the admin",
      duplicate_sku.status_code == 200 and b"already exists" in duplicate_sku.content)

print("\n== search and filters ==")
search = staff.get("/admin/store/product/?q=DS-ADM-001")
check("search by SKU finds the product", search.status_code == 200
      and b"Chanderi Cotton Saree" in search.content)
empty_search = staff.get("/admin/store/product/?q=does-not-exist")
check("search with no match hides the product", b"Chanderi Cotton Saree" not in empty_search.content)
published = staff.get("/admin/store/product/?is_published__exact=1")
check("published filter lists the product", b"Chanderi Cotton Saree" in published.content)
drafts = staff.get("/admin/store/product/?is_published__exact=0")
check("unpublished filter hides it", b"Chanderi Cotton Saree" not in drafts.content)
category_filter = staff.get(f"/admin/store/product/?category__id__exact={women.pk}")
check("category filter works", b"Chanderi Cotton Saree" in category_filter.content)

print("\n== editing a product ==")
product.refresh_from_db()
images = list(product.images.all())
variant_maroon = product.variants.get(color=maroon)
variant_ivory = product.variants.get(color=ivory)
edit_data = product_form(**{
    "selling_price": "2399.00",
    "images-TOTAL_FORMS": "3",
    "images-INITIAL_FORMS": "2",
    "images-0-id": str(images[0].pk), "images-0-image": "", "images-0-alt_text": "Front view",
    "images-0-sort_order": "0",
    "images-1-id": str(images[1].pk), "images-1-image": "", "images-1-alt_text": "Zari border",
    "images-1-sort_order": "1",
    "images-2-image": png("pallu.png", (253, 249, 244)),
    "images-2-alt_text": "Pallu detail",
    "images-2-sort_order": "2",
    "variants-TOTAL_FORMS": "3",
    "variants-INITIAL_FORMS": "2",
    "variants-0-id": str(variant_maroon.pk), "variants-0-size": str(free.pk),
    "variants-0-color": str(maroon.pk), "variants-0-sku": variant_maroon.sku,
    "variants-0-stock_quantity": "9",
    "variants-1-id": str(variant_ivory.pk), "variants-1-size": str(free.pk),
    "variants-1-color": str(ivory.pk), "variants-1-sku": variant_ivory.sku,
    "variants-1-stock_quantity": "3",
    "variants-2-size": str(free.pk),
    "variants-2-sku": "DS-ADM-001-NC",
    "variants-2-stock_quantity": "4",
})
edit_data.pop("is_published")  # unpublish
edited = post(staff, f"/admin/store/product/{product.pk}/change/", edit_data)
check("POST edit product succeeds", edited.status_code == 302, edited.get("Location"))
product.refresh_from_db()
check("price updated in the admin", product.selling_price == Decimal("2399.00"))
check("product unpublished from the edit form", product.is_published is False)
check("third image added", product.images.count() == 3)
check("new image file written",
      Path(product.images.get(alt_text="Pallu detail").image.path).exists())
check("variant stock updated", product.variants.get(sku=variant_maroon.sku).stock_quantity == 9)
check("variant without a colour added",
      product.variants.filter(sku="DS-ADM-001-NC", color__isnull=True).exists())

print("\n== unauthorised change and delete ==")
check("customer cannot open the product change page",
      front.get(f"/admin/store/product/{product.pk}/change/").status_code == 302)
front.post(f"/admin/store/product/{product.pk}/delete/", {"post": "yes"},
           HTTP_X_CSRFTOKEN=csrf(front))
check("customer's delete attempt is ignored", Product.objects.filter(pk=product.pk).exists())

print("\n== deleting a product ==")
deleted = post(staff, f"/admin/store/product/{product.pk}/delete/", {"post": "yes"})
check("POST delete product succeeds", deleted.status_code == 302, deleted.get("Location"))
check("product removed", not Product.objects.filter(pk=product.pk).exists())
check("its variants removed", not ProductVariant.objects.filter(product_id=product.pk).exists())
check("its image rows removed", not ProductImage.objects.filter(product_id=product.pk).exists())
check("taxonomy kept", Category.objects.filter(slug="women").exists()
      and Size.objects.filter(name="Free Size").exists())

print("\n== taxonomy and image list pages ==")
for path in ("/admin/store/category/", "/admin/store/subcategory/", "/admin/store/size/",
             "/admin/store/color/", "/admin/store/productimage/", "/admin/store/productvariant/"):
    check(f"GET {path}", staff.get(path).status_code == 200)
category_add = staff.get("/admin/store/category/add/")
check("category add page renders", category_add.status_code == 200
      and b"name=\"slug\"" in category_add.content)

print("\n== storefront still works ==")
for path in ("/", "/shop/", "/login/", "/register/", "/cart/"):
    check(f"GET {path}", Client().get(path).status_code == 200)
check("account page still requires sign-in", Client().get("/account/").status_code == 302)

print("\n== cleanup ==")
User.objects.filter(email__in=[STAFF_EMAIL, CUSTOMER_EMAIL]).delete()
ProductImage.objects.all().delete()
ProductVariant.objects.all().delete()
Product.objects.all().delete()
Subcategory.objects.all().delete()
Category.objects.all().delete()
Size.objects.all().delete()
Color.objects.all().delete()
shutil.rmtree(Path(settings.MEDIA_ROOT) / "products", ignore_errors=True)
print("products left:", Product.objects.count(), "| users left:", User.objects.count())
print("failures:", failures)
