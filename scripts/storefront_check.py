"""Storefront ↔ PostgreSQL integration checks.

Run with: python manage.py shell < scripts/storefront_check.py

Creates its own temporary categories, sizes, colours, products, images and
variants (every slug and email is prefixed), drives the Django admin to change
them, and then removes exactly what it created — no existing product or user is
touched. Uploaded test images are deleted from MEDIA_ROOT too.
"""

import re
import shutil
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from PIL import Image

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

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

STAFF_EMAIL = "tmp.catalogue.staff@dreamsshopee.test"
STAFF_PASSWORD = "Temp-Catalogue-2026"
TEMP_SLUG_PREFIX = "tmp-"

failures = 0


def check(label, passed, detail=""):
    global failures
    if not passed:
        failures += 1
    suffix = f" — {detail}" if detail else ""
    print(f"{'PASS' if passed else 'FAIL'} | {label}{suffix}")
    return passed


def png(name, color=(102, 34, 77)):
    buffer = BytesIO()
    Image.new("RGB", (40, 48), color).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def page(client, path):
    return client.get(path)


def has(response, text):
    return text.encode() in response.content


def first_index(response, text):
    return response.content.find(text.encode())


def appears_before(response, first, second):
    """True only when both labels are on the page and ``first`` comes first."""
    left = first_index(response, first)
    right = first_index(response, second)
    return left != -1 and right != -1 and left < right


# ---------------------------------------------------------------------------
# Snapshot what already exists so cleanup can be proven non-destructive
# ---------------------------------------------------------------------------
existing_products = list(
    Product.objects.exclude(slug__startswith=TEMP_SLUG_PREFIX).values_list("pk", flat=True)
)
existing_users = list(
    User.objects.exclude(email=STAFF_EMAIL).values_list("pk", flat=True)
)
existing_categories = list(
    Category.objects.exclude(slug__startswith=TEMP_SLUG_PREFIX).values_list("pk", flat=True)
)

print("== storefront before the temporary catalogue ==")
anon = Client()
if not Product.objects.filter(is_published=True, is_new_arrival=True).exists():
    check(
        "home shows the new-arrivals empty state when nothing is flagged new",
        has(page(anon, "/"), "New arrivals will show up here"),
    )
if not Product.objects.filter(is_published=True, is_on_sale=True).exists():
    check(
        "sale page renders an empty state when nothing is on sale",
        page(anon, "/sale/").status_code == 200
        and has(page(anon, "/sale/"), "No pieces match those filters"),
    )

# ---------------------------------------------------------------------------
# Temporary catalogue
# ---------------------------------------------------------------------------
print("\n== creating the temporary catalogue ==")
Product.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).delete()
Subcategory.objects.filter(category__slug__startswith=TEMP_SLUG_PREFIX).delete()
Category.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).delete()
Size.objects.filter(name__startswith="TMP ").delete()
Color.objects.filter(name__startswith="TMP ").delete()
User.objects.filter(email=STAFF_EMAIL).delete()

women = Category.objects.create(
    name="TMP Women", slug="tmp-women", description="Temp women's collection"
)
men = Category.objects.create(
    name="TMP Men", slug="tmp-men", description="Temp men's collection"
)
kids = Category.objects.create(name="TMP Kids", slug="tmp-kids", description="")
empty_category = Category.objects.create(
    name="TMP Empty", slug="tmp-empty", description="Nothing here yet"
)

sarees = Subcategory.objects.create(category=women, name="TMP Sarees", slug="tmp-sarees")
kurtis = Subcategory.objects.create(category=women, name="TMP Kurtis", slug="tmp-kurtis")
shirts = Subcategory.objects.create(category=men, name="TMP Shirts", slug="tmp-shirts")
pants = Subcategory.objects.create(category=men, name="TMP Pants", slug="tmp-pants")
boys = Subcategory.objects.create(category=kids, name="TMP Boys", slug="tmp-boys")

free = Size.objects.create(name="TMP Free Size", sort_order=10)
small = Size.objects.create(name="TMP S", sort_order=1)
medium = Size.objects.create(name="TMP M", sort_order=2)
large = Size.objects.create(name="TMP L", sort_order=3)
kid_size = Size.objects.create(name="TMP 2-3Y", sort_order=4)

white = Color.objects.create(name="TMP White", hex_code="#f5f3ee")
navy = Color.objects.create(name="TMP Navy", hex_code="#1f2a44")
plum = Color.objects.create(name="TMP Plum", hex_code="#6b2a4e")
mustard = Color.objects.create(name="TMP Mustard", hex_code="#d3a22b")

staff = User.objects.create_superuser(
    email=STAFF_EMAIL, password=STAFF_PASSWORD, first_name="Temp"
)

temp_slugs = []


def make_product(name, slug, category, subcategory, original, selling, **extra):
    product = Product.objects.create(
        name=name,
        slug=slug,
        sku=f"TMP-{slug.upper()}"[:60],
        category=category,
        subcategory=subcategory,
        description=extra.pop("description", "A temporary product created by the integration check."),
        fabric=extra.pop("fabric", "Temp fabric"),
        care_instructions=extra.pop("care_instructions", ""),
        original_price=Decimal(str(original)),
        selling_price=Decimal(str(selling)),
        **extra,
    )
    temp_slugs.append(slug)
    return product


linen = make_product(
    "TMP Linen Shirt", "tmp-linen-shirt", men, shirts, 1499, 1199,
    is_new_arrival=True, description="Breathable temporary linen shirt for testing.",
    fabric="TMP Linen",
)
linen.sizes.set([small, medium, large])
linen.colors.set([white, navy])
ProductImage.objects.create(product=linen, image=png("front.png"), alt_text="Front", sort_order=0)
ProductImage.objects.create(product=linen, image=png("back.png", (200, 180, 160)), alt_text="Back", sort_order=1)
ProductVariant.objects.create(product=linen, size=small, color=white, sku="TMP-LINEN-S-W", stock_quantity=5)
ProductVariant.objects.create(product=linen, size=medium, color=navy, sku="TMP-LINEN-M-N", stock_quantity=0)
ProductVariant.objects.create(product=linen, size=large, color=white, sku="TMP-LINEN-L-W", stock_quantity=2)

saree = make_product(
    "TMP Silk Saree", "tmp-silk-saree", women, sarees, 5999, 4799,
    is_new_arrival=True, is_on_sale=True, description="Temporary silk saree with a zari border.",
)
saree.sizes.set([free])
saree.colors.set([plum])
ProductImage.objects.create(product=saree, image=png("saree.png"), alt_text="Saree", sort_order=0)
ProductVariant.objects.create(product=saree, size=free, color=plum, sku="TMP-SAREE-F-P", stock_quantity=3)

kurti = make_product(
    "TMP Cotton Kurti", "tmp-cotton-kurti", women, kurtis, 1299, 1299,
    description="Temporary cotton kurti, sold out on purpose.",
)
kurti.sizes.set([medium, large])
kurti.colors.set([mustard])
ProductVariant.objects.create(product=kurti, size=medium, color=mustard, sku="TMP-KURTI-M", stock_quantity=0)
ProductVariant.objects.create(product=kurti, size=large, color=mustard, sku="TMP-KURTI-L", stock_quantity=0)

# No image and no variants: exercises the image fallback and unavailable stock.
kids_tee = make_product(
    "TMP Kids Tee", "tmp-kids-tee", kids, boys, 399, 399,
    description="Temporary kids tee without a photograph.",
)
kids_tee.sizes.set([kid_size])

chinos = make_product(
    "TMP Sale Chinos", "tmp-sale-chinos", men, pants, 1399, 999,
    is_on_sale=True, description="Temporary chinos on sale.",
)
chinos.sizes.set([medium])
chinos.colors.set([navy])
ProductVariant.objects.create(product=chinos, size=medium, color=navy, sku="TMP-CHINO-M", stock_quantity=4)

draft = make_product(
    "TMP Draft Shirt", "tmp-draft-shirt", men, shirts, 899, 899,
    is_published=False, description="Temporary unpublished product.",
)

for number in range(1, 6):
    filler = make_product(
        f"TMP 0{number} Filler", f"tmp-filler-{number}", men, shirts, 499, 499,
        description="Temporary filler product for pagination.",
    )
    ProductVariant.objects.create(
        product=filler, size=small, color=white,
        sku=f"TMP-FILL-{number}", stock_quantity=2,
    )

check("temporary catalogue created", Product.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).count() == 11)

# ---------------------------------------------------------------------------
# Storefront reads the database
# ---------------------------------------------------------------------------
print("\n== shop listing ==")
shop = page(anon, "/shop/")
check("shop page renders", shop.status_code == 200)
second_page = page(anon, "/shop/?page=2")
shop_all = shop.content + second_page.content
check(
    "shop lists published products across pages",
    all(
        product.name.encode() in shop_all
        for product in (linen, saree, kurti, kids_tee, chinos)
    ),
)
check("shop hides the unpublished product", not has(shop, "TMP Draft Shirt"))
check("first page holds one page of products (9 cards)", shop.content.count(b"data-add-to-cart") == 9)
check("pagination links to page 2", has(shop, "page=2"))
check("second page renders the remaining product", second_page.status_code == 200
      and second_page.content.count(b"data-add-to-cart") == 1)

print("\n== product detail ==")
detail = page(anon, "/product/tmp-linen-shirt/")
check("detail page renders", detail.status_code == 200)
check("detail shows the database name", has(detail, "TMP Linen Shirt"))
check("detail shows the database description", has(detail, "Breathable temporary linen shirt for testing."))
check("detail shows the database fabric", has(detail, "TMP Linen"))
check("detail shows the selling price", has(detail, "₹1,199"))
check(
    "detail shows every size",
    all(has(detail, size) for size in ("TMP S", "TMP M", "TMP L")),
)
check(
    "detail shows every colour",
    all(has(detail, colour) for colour in ("TMP White", "TMP Navy")),
)
check("detail uses the uploaded primary image", has(detail, "/media/products/tmp-linen-shirt/"))
image_url = re.search(r'src="(/media/[^"]+)', detail.content.decode()).group(1)
served_image = page(anon, image_url)
check("uploaded image is served", served_image.status_code == 200)
served_image.close()
check("detail marks a sold-out size as unavailable",
      bool(re.search(r'data-option-size="TMP M"\s+disabled', detail.content.decode())))
check("detail marks a sold-out colour as unavailable",
      bool(re.search(r'data-option-color="TMP Navy"\s+disabled', detail.content.decode())))
check("detail reports aggregate stock", has(detail, "In stock"))

saree_page = page(anon, "/product/tmp-silk-saree/")
check("low stock is reported", has(saree_page, "Only 3 left"))
check("sale flag drives the discount badge", has(saree_page, "20% off"))
check("sale product shows the original price struck through", has(saree_page, "₹5,999"))
check("sale flag drives the saving line", has(saree_page, "Save ₹1,200"))
check("a product with no discount shows no strike-through price", not has(detail, "₹1,499"))

kurti_page = page(anon, "/product/tmp-cotton-kurti/")
check("a fully sold-out product says out of stock", has(kurti_page, "Out of stock"))
check("out-of-stock sizes are disabled",
      bool(re.search(r'data-option-size="TMP M"\s+disabled', kurti_page.content.decode())))

tee_page = page(anon, "/product/tmp-kids-tee/")
check("a product with no image falls back gracefully", tee_page.status_code == 200
      and "data-gallery-main" not in tee_page.content.decode())
check("a product with no variants is out of stock", has(tee_page, "Out of stock"))

check("unpublished product detail is a 404", page(anon, "/product/tmp-draft-shirt/").status_code == 404)
check("missing product detail is a 404", page(anon, "/product/nope/").status_code == 404)

print("\n== search, filters, sorting ==")
search = page(anon, "/shop/?q=linen")
check("search matches the product name/description", has(search, "TMP Linen Shirt") and not has(search, "TMP Silk Saree"))
search_fabric = page(anon, "/shop/?q=zari")
check("search matches the description", has(search_fabric, "TMP Silk Saree"))
search_miss = page(anon, "/shop/?q=nothing-matches-this")
check("search with no matches shows the empty state", has(search_miss, "No pieces match those filters"))

by_size = page(anon, "/shop/?size=TMP+Free+Size")
check("size filter uses database records", has(by_size, "TMP Silk Saree") and not has(by_size, "TMP Linen Shirt"))
by_color = page(anon, "/shop/?color=TMP+Plum")
check("colour filter uses database records", has(by_color, "TMP Silk Saree") and not has(by_color, "TMP Cotton Kurti"))
by_price = page(anon, "/shop/?min=1000&max=1400")
check("price range filters on selling price", has(by_price, "TMP Linen Shirt")
      and has(by_price, "TMP Cotton Kurti") and not has(by_price, "TMP Silk Saree"))

price_asc = page(anon, "/shop/?sort=price-asc")
check("sort by price ascending", appears_before(price_asc, "TMP Kids Tee", "TMP 01 Filler"))
price_desc = page(anon, "/shop/?sort=price-desc")
check("sort by price descending", appears_before(price_desc, "TMP Silk Saree", "TMP Linen Shirt"))
discount_sort = page(anon, "/shop/?sort=discount")
check("sort by biggest discount", appears_before(discount_sort, "TMP Silk Saree", "TMP Sale Chinos"))
name_sort = page(anon, "/shop/?sort=name")
check("sort by name", appears_before(name_sort, "TMP 01 Filler", "TMP Cotton Kurti"))

print("\n== categories, flags and empty states ==")
women_page = page(anon, "/shop/tmp-women/")
check("category page lists only that category", has(women_page, "TMP Silk Saree")
      and has(women_page, "TMP Cotton Kurti") and not has(women_page, "TMP Linen Shirt"))
sarees_page = page(anon, "/shop/tmp-women/tmp-sarees/")
check("subcategory page lists only that collection", has(sarees_page, "TMP Silk Saree")
      and not has(sarees_page, "TMP Cotton Kurti"))
empty_page = page(anon, "/shop/tmp-empty/")
check("category with no products shows the empty state", empty_page.status_code == 200
      and has(empty_page, "No pieces match those filters"))
check("unknown category is still a 404", page(anon, "/shop/tmp-nope/").status_code == 404)

new_page = page(anon, "/new-arrivals/")
check("new arrivals page follows the flag", has(new_page, "TMP Linen Shirt")
      and has(new_page, "TMP Silk Saree") and not has(new_page, "TMP Cotton Kurti"))
sale_page = page(anon, "/sale/")
check("sale page follows the flag", has(sale_page, "TMP Silk Saree")
      and has(sale_page, "TMP Sale Chinos") and not has(sale_page, "TMP Linen Shirt"))

home_page = page(anon, "/")
check("home page renders", home_page.status_code == 200)
check("home categories come from the database", has(home_page, "TMP Women") and has(home_page, "TMP Empty"))
check("home new arrivals use the flag", has(home_page, "TMP Silk Saree"))
check("home hides drafts", not has(home_page, "TMP Draft Shirt"))
check("header navigation comes from the database", has(home_page, "/shop/tmp-women/"))

# ---------------------------------------------------------------------------
# Admin -> storefront
# ---------------------------------------------------------------------------
print("\n== admin changes reach the storefront ==")
admin_client = Client()
admin_client.force_login(staff)


def change_payload(product, **overrides):
    images = list(product.images.all())
    variants = list(product.variants.all())
    data = {
        "name": product.name,
        "slug": product.slug,
        "sku": product.sku,
        "category": str(product.category_id),
        "subcategory": str(product.subcategory_id or ""),
        "description": product.description,
        "fabric": product.fabric,
        "care_instructions": product.care_instructions,
        "original_price": str(product.original_price),
        "selling_price": str(product.selling_price),
        "sizes": [str(size.pk) for size in product.sizes.all()],
        "colors": [str(color.pk) for color in product.colors.all()],
        "is_published": "on" if product.is_published else "",
        "is_new_arrival": "on" if product.is_new_arrival else "",
        "is_on_sale": "on" if product.is_on_sale else "",
        "images-TOTAL_FORMS": str(len(images)),
        "images-INITIAL_FORMS": str(len(images)),
        "images-MIN_NUM_FORMS": "0",
        "images-MAX_NUM_FORMS": "1000",
        "variants-TOTAL_FORMS": str(len(variants)),
        "variants-INITIAL_FORMS": str(len(variants)),
        "variants-MIN_NUM_FORMS": "0",
        "variants-MAX_NUM_FORMS": "1000",
        "_save": "Save",
    }
    for index, image in enumerate(images):
        data[f"images-{index}-id"] = str(image.pk)
        data[f"images-{index}-image"] = ""
        data[f"images-{index}-alt_text"] = image.alt_text
        data[f"images-{index}-sort_order"] = str(image.sort_order)
    for index, variant in enumerate(variants):
        data[f"variants-{index}-id"] = str(variant.pk)
        data[f"variants-{index}-size"] = str(variant.size_id or "")
        data[f"variants-{index}-color"] = str(variant.color_id or "")
        data[f"variants-{index}-sku"] = variant.sku
        data[f"variants-{index}-stock_quantity"] = str(variant.stock_quantity)
    data.update(overrides)
    return data


check("admin change page renders", admin_client.get(f"/admin/store/product/{linen.pk}/change/").status_code == 200)
edited = admin_client.post(
    f"/admin/store/product/{linen.pk}/change/",
    change_payload(linen, name="TMP Linen Shirt Edited", selling_price="1099.00"),
)
check("product edited through the admin", edited.status_code == 302, edited.get("Location"))
updated = page(anon, "/product/tmp-linen-shirt/")
check("new name appears on the storefront", has(updated, "TMP Linen Shirt Edited"))
check("new price appears on the storefront", has(updated, "₹1,099"))

unlisted = admin_client.post(
    f"/admin/store/product/{linen.pk}/change/", change_payload(linen, is_published="")
)
check("product unpublished through the admin", unlisted.status_code == 302)
check("unpublished product disappears from the shop", not has(page(anon, "/shop/"), "TMP Linen Shirt Edited"))
check("unpublished product detail 404s", page(anon, "/product/tmp-linen-shirt/").status_code == 404)

published = admin_client.post(
    f"/admin/store/product/{draft.pk}/change/",
    change_payload(draft, is_published="on", is_new_arrival="on"),
)
check("draft published through the admin", published.status_code == 302)
check("newly published product appears in the shop", has(page(anon, "/shop/"), "TMP Draft Shirt"))
check("newly published product detail works", page(anon, "/product/tmp-draft-shirt/").status_code == 200)
check("newly published product shows under new arrivals", has(page(anon, "/new-arrivals/"), "TMP Draft Shirt"))

# ---------------------------------------------------------------------------
# Cleanup: only what this script created
# ---------------------------------------------------------------------------
print("\n== cleanup ==")
media_root = Path(settings.MEDIA_ROOT)
for slug in temp_slugs:
    shutil.rmtree(media_root / "products" / slug, ignore_errors=True)

ProductImage.objects.filter(product__slug__startswith=TEMP_SLUG_PREFIX).delete()
ProductVariant.objects.filter(product__slug__startswith=TEMP_SLUG_PREFIX).delete()
Product.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).delete()
Subcategory.objects.filter(category__slug__startswith=TEMP_SLUG_PREFIX).delete()
Category.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).delete()
Size.objects.filter(name__startswith="TMP ").delete()
Color.objects.filter(name__startswith="TMP ").delete()
staff.delete()

check("temporary products removed", not Product.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).exists())
check("temporary categories removed", not Category.objects.filter(slug__startswith=TEMP_SLUG_PREFIX).exists())
check("temporary sizes and colours removed",
      not Size.objects.filter(name__startswith="TMP ").exists()
      and not Color.objects.filter(name__startswith="TMP ").exists())
check("temporary staff account removed", not User.objects.filter(email=STAFF_EMAIL).exists())
check("temporary image folders removed",
      not any((media_root / "products" / slug).exists() for slug in temp_slugs))
check("existing products untouched",
      list(Product.objects.values_list("pk", flat=True)) == existing_products)
check("existing users untouched",
      sorted(User.objects.values_list("pk", flat=True)) == sorted(existing_users))
check("existing categories untouched",
      sorted(Category.objects.values_list("pk", flat=True)) == sorted(existing_categories))

print("\n== after cleanup ==")
check("shop page still renders", page(anon, "/shop/").status_code == 200)
check("sale page still renders", page(anon, "/sale/").status_code == 200)
check("new arrivals page still renders", page(anon, "/new-arrivals/").status_code == 200)
check("home page still renders", page(anon, "/").status_code == 200)
check("storefront no longer shows temporary products",
      not has(page(anon, "/shop/"), "TMP Silk Saree"))
check("account page still requires sign-in", page(anon, "/account/").status_code == 302)

print(f"\nfailures: {failures}")
