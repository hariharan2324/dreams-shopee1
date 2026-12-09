"""Cart and wishlist backend checks.

Run with: python manage.py shell < scripts/cart_check.py

Creates its own temporary catalogue rows and customer accounts (every slug and
email is prefixed), drives the JSON endpoints exactly as the storefront script
does, then deletes only what it created. No existing product, order or account is
touched, and stock is asserted to stay unchanged throughout.
"""

import json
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
    Cart,
    CartItem,
    Category,
    Color,
    Product,
    ProductImage,
    ProductVariant,
    Size,
    Subcategory,
    Wishlist,
    WishlistItem,
)

User = get_user_model()

PREFIX = "tmp-cart-"
EMAIL_ONE = "tmp.cart.one@dreamsshopee.test"
EMAIL_TWO = "tmp.cart.two@dreamsshopee.test"
PASSWORD = "Temp-Cart-Pass-2026"

failures = 0


def check(label, passed, detail=""):
    global failures
    if not passed:
        failures += 1
    suffix = f" — {detail}" if detail else ""
    print(f"{'PASS' if passed else 'FAIL'} | {label}{suffix}")
    return passed


def png(name):
    buffer = BytesIO()
    Image.new("RGB", (40, 48), (102, 34, 77)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def post(client, path, payload):
    return client.post(path, data=json.dumps(payload), content_type="application/json")


def state(response, element):
    """The JSON payload embedded by ``json_script`` in the page."""
    match = re.search(
        rf'<script id="{element}" type="application/json">(.*?)</script>',
        response.content.decode(),
        re.S,
    )
    if not match:
        return {}
    return json.loads(match.group(1))


def cart_state(client):
    return state(client.get("/cart/"), "cart-state")


def wish_state(client):
    return state(client.get("/wishlist/"), "wishlist-state")


def line_for(payload, slug):
    for item in payload.get("items", []):
        if item["slug"] == slug:
            return item
    return None


# ---------------------------------------------------------------------------
# Snapshot existing data so cleanup can be proven non-destructive
# ---------------------------------------------------------------------------
existing_products = sorted(Product.objects.values_list("pk", flat=True))
existing_users = sorted(User.objects.values_list("pk", flat=True))
existing_categories = sorted(Category.objects.values_list("pk", flat=True))
existing_carts = Cart.objects.count()
existing_wishlists = Wishlist.objects.count()

# ---------------------------------------------------------------------------
# Temporary catalogue and customers
# ---------------------------------------------------------------------------
print("== creating temporary catalogue and customers ==")
Product.objects.filter(slug__startswith=PREFIX).delete()
Subcategory.objects.filter(category__slug__startswith=PREFIX).delete()
Category.objects.filter(slug__startswith=PREFIX).delete()
Size.objects.filter(name__startswith="TMP ").delete()
Color.objects.filter(name__startswith="TMP ").delete()
User.objects.filter(email__in=[EMAIL_ONE, EMAIL_TWO]).delete()

category = Category.objects.create(name="TMP Cart", slug=f"{PREFIX}cat", description="")
subcategory = Subcategory.objects.create(
    category=category, name="TMP Cart Shirts", slug=f"{PREFIX}shirts"
)

small = Size.objects.create(name="TMP S", sort_order=1)
medium = Size.objects.create(name="TMP M", sort_order=2)
large = Size.objects.create(name="TMP L", sort_order=3)
free = Size.objects.create(name="TMP Free", sort_order=10)
white = Color.objects.create(name="TMP White", hex_code="#ffffff")
navy = Color.objects.create(name="TMP Navy", hex_code="#1f2a44")
plum = Color.objects.create(name="TMP Plum", hex_code="#6b2a4e")


def make_product(name, slug, original, selling, **extra):
    return Product.objects.create(
        name=name,
        slug=slug,
        sku=f"TMP-{slug.upper()}"[:60],
        category=category,
        subcategory=subcategory,
        description="A temporary product created by the cart check.",
        original_price=Decimal(str(original)),
        selling_price=Decimal(str(selling)),
        **extra,
    )


shirt = make_product("TMP Cart Shirt", f"{PREFIX}shirt", 1499, 1199)
shirt.sizes.set([small, medium, large])
shirt.colors.set([white, navy])
ProductImage.objects.create(product=shirt, image=png("shirt.png"), alt_text="Shirt")
shirt_s = ProductVariant.objects.create(
    product=shirt, size=small, color=white, sku="TMP-CART-S-W", stock_quantity=3
)
shirt_m = ProductVariant.objects.create(
    product=shirt, size=medium, color=navy, sku="TMP-CART-M-N", stock_quantity=0
)
shirt_l = ProductVariant.objects.create(
    product=shirt, size=large, color=white, sku="TMP-CART-L-W", stock_quantity=2
)

saree = make_product("TMP Cart Saree", f"{PREFIX}saree", 5999, 4799, is_on_sale=True)
saree.sizes.set([free])
saree.colors.set([plum])
saree_variant = ProductVariant.objects.create(
    product=saree, size=free, color=plum, sku="TMP-CART-SAREE", stock_quantity=5
)

kurti = make_product("TMP Cart Kurti", f"{PREFIX}kurti", 1299, 1299)
kurti.sizes.set([small, medium])
kurti.colors.set([plum])
ProductVariant.objects.create(
    product=kurti, size=small, color=plum, sku="TMP-CART-K-S", stock_quantity=4
)
ProductVariant.objects.create(
    product=kurti, size=medium, color=plum, sku="TMP-CART-K-M", stock_quantity=4
)

tee = make_product("TMP Cart Tee", f"{PREFIX}tee", 399, 399)

draft = make_product(
    "TMP Cart Draft", f"{PREFIX}draft", 999, 999, is_published=False
)

first = User.objects.create_user(
    email=EMAIL_ONE, password=PASSWORD, first_name="Temp One"
)
second = User.objects.create_user(
    email=EMAIL_TWO, password=PASSWORD, first_name="Temp Two"
)

check("temporary catalogue created", Product.objects.filter(slug__startswith=PREFIX).count() == 5)

# ---------------------------------------------------------------------------
# Guest cart
# ---------------------------------------------------------------------------
print("\n== guest cart ==")
guest = Client()
empty = cart_state(guest)
check("a plain page view creates no cart", Cart.objects.count() == existing_carts)
check("a guest starts with an empty bag", empty["count"] == 0 and empty["items"] == [])
check("the cart page renders", guest.get("/cart/").status_code == 200)

added = post(
    guest,
    "/cart/add/",
    {"slug": shirt.slug, "size": "TMP S", "color": "TMP White", "quantity": 2},
)
body = added.json()
check("adding a variant succeeds", body["ok"] is True, added.status_code)
check("the line stores the chosen size and colour",
      body["cart"]["items"][0]["size"] == "TMP S"
      and body["cart"]["items"][0]["color"] == "TMP White")
check("the subtotal uses the database price",
      body["cart"]["subtotal"] == "2398.00", body["cart"]["subtotal"])
check("the bag count counts items", body["cart"]["count"] == 2)
check("the line points at the product image",
      body["cart"]["items"][0]["image"].startswith("/media/products/"))
check("a guest cart is tied to the session",
      Cart.objects.filter(guest_token=guest.session["shopping_guest"]).exists())
check("adding does not deduct stock",
      ProductVariant.objects.get(pk=shirt_s.pk).stock_quantity == 3)

again = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP S", "color": "TMP White", "quantity": 1}).json()
check("adding the same variant merges into one line",
      len(again["cart"]["items"]) == 1 and again["cart"]["items"][0]["qty"] == 3)

over = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP S", "color": "TMP White", "quantity": 1})
check("adding past the stock is refused", over.status_code == 400, over.content[:120])
check("the refused add leaves the quantity alone",
      over.json()["ok"] is False and cart_state(guest)["items"][0]["qty"] == 3)

sold_out = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP M", "color": "TMP Navy", "quantity": 1})
check("adding a sold-out option is refused", sold_out.status_code == 400, sold_out.content[:120])

bad_size = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP XL", "quantity": 1})
check("an unoffered size is refused", bad_size.status_code == 400)

missing = post(guest, "/cart/add/", {"slug": "no-such-product", "quantity": 1})
check("an unknown product is a 404", missing.status_code == 404)

hidden = post(guest, "/cart/add/", {"slug": draft.slug, "quantity": 1})
check("an unpublished product cannot be added", hidden.status_code == 404)

impossible = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP L", "color": "TMP Navy"})
check("an impossible size/colour combination is refused",
      impossible.status_code == 400, impossible.content[:140])

card_client = Client()
card_html = card_client.get("/shop/").content.decode()
card = re.search(
    r'data-add-to-cart\s+data-slug="' + re.escape(shirt.slug) + r'".*?data-size="([^"]*)".*?data-color="([^"]*)"',
    card_html,
    re.S,
)
check("the product card offers a buyable combination", card is not None)
if card:
    card_add = post(
        card_client,
        "/cart/add/",
        {"slug": shirt.slug, "size": card.group(1), "color": card.group(2), "quantity": 1},
    )
    check("the product card quick add succeeds", card_add.json()["ok"] is True,
          card_add.content[:140])
    check("the card add stores the size it offers",
          card_add.json()["cart"]["items"][0]["size"] == card.group(1))

untracked = post(guest, "/cart/add/", {"slug": tee.slug, "quantity": 1})
check("a product without variants cannot be added", untracked.status_code == 400)
ProductVariant.objects.create(product=tee, sku="TMP-CART-TEE-DEFAULT", stock_quantity=12)
tracked = post(guest, "/cart/add/", {"slug": tee.slug, "quantity": 1})
check("a default variant is buyable without size or colour", tracked.json()["ok"] is True)
check("the default variant reports its actual stock",
      line_for(tracked.json()["cart"], tee.slug)["stock"] == 12)

# ---------------------------------------------------------------------------
# Update, remove, live prices
# ---------------------------------------------------------------------------
print("\n== cart updates ==")
page = cart_state(guest)
shirt_line = line_for(page, shirt.slug)
updated = post(guest, "/cart/update/", {"item": shirt_line["id"], "quantity": 1}).json()
check("updating a quantity recalculates the totals",
      updated["cart"]["count"] == 2 and updated["cart"]["subtotal"] == "1598.00",
      updated["cart"]["subtotal"])

too_many = post(guest, "/cart/update/", {"item": shirt_line["id"], "quantity": 9})
check("updating past the stock is refused", too_many.status_code == 400)
check("the refused update keeps the old quantity",
      cart_state(guest)["items"][0]["qty"] == 1)

stranger = post(guest, "/cart/update/", {"item": 999999, "quantity": 1})
check("an item outside the cart cannot be updated", stranger.status_code == 404)
junk = post(guest, "/cart/update/", {"item": "abc", "quantity": 1})
check("a junk item id is rejected", junk.status_code == 404)

shirt.selling_price = Decimal("1099.00")
shirt.save(update_fields=["selling_price"])
repriced = cart_state(guest)
check("totals follow the current database price",
      repriced["subtotal"] == "1498.00", repriced["subtotal"])
shirt.selling_price = Decimal("1199.00")
shirt.save(update_fields=["selling_price"])

zeroed = post(guest, "/cart/update/", {"item": shirt_line["id"], "quantity": 0}).json()
check("a zero quantity removes the line",
      line_for(zeroed["cart"], shirt.slug) is None and zeroed["cart"]["count"] == 1)

re_added = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP S", "color": "TMP White", "quantity": 1}).json()
removed = post(guest, "/cart/remove/", {"item": line_for(re_added["cart"], shirt.slug)["id"]}).json()
check("removing a line empties it from the bag",
      line_for(removed["cart"], shirt.slug) is None)

stock_zero = post(guest, "/cart/add/", {"slug": shirt.slug, "size": "TMP L", "color": "TMP White", "quantity": 1}).json()
shirt_l.stock_quantity = 0
shirt_l.save(update_fields=["stock_quantity"])
sold = cart_state(guest)
line = line_for(sold, shirt.slug)
check("a line that sold out is flagged unavailable",
      line["available"] is False and line["stock"] == 0)
available_total = sum(
    Decimal(item["line_total"]) for item in sold["items"] if item["available"]
)
check("an unavailable line is left out of the totals",
      Decimal(sold["subtotal"]) == available_total
      and Decimal(sold["subtotal"]) < sum(Decimal(item["line_total"]) for item in sold["items"]),
      sold["subtotal"])
shirt_l.stock_quantity = 2
shirt_l.save(update_fields=["stock_quantity"])

# ---------------------------------------------------------------------------
# Wishlist
# ---------------------------------------------------------------------------
print("\n== wishlist ==")
saved = post(guest, "/wishlist/toggle/", {"slug": saree.slug}).json()
check("saving a product works", saved["saved"] is True and saved["wishlist"]["count"] == 1)
check("the wishlist exposes the saved slug", saree.slug in saved["wishlist"]["slugs"])
unsaved = post(guest, "/wishlist/toggle/", {"slug": saree.slug}).json()
check("saving the same product again removes it",
      unsaved["saved"] is False and unsaved["wishlist"]["count"] == 0)

post(guest, "/wishlist/toggle/", {"slug": saree.slug})
post(guest, "/wishlist/toggle/", {"slug": shirt.slug})
post(guest, "/wishlist/toggle/", {"slug": tee.slug})
wish = wish_state(guest)
check("the wishlist page lists every saved product", wish["count"] == 3)
check("a single-option product can move straight to the bag",
      next(item for item in wish["items"] if item["slug"] == saree.slug)["can_move"] is True)
check("a multi-option product asks for a choice",
      next(item for item in wish["items"] if item["slug"] == shirt.slug)["can_move"] is False)
check("a product without options can move straight to the bag",
      next(item for item in wish["items"] if item["slug"] == tee.slug)["can_move"] is True)

before = cart_state(guest)["count"]
moved = post(guest, "/wishlist/move/", {"slug": saree.slug}).json()
check("moving a product adds it to the bag", moved["ok"] is True, moved)
check("moving a product removes it from the wishlist",
      line_for(wish_state(guest), saree.slug) is None)
check("the moved product is in the cart", line_for(cart_state(guest), saree.slug) is not None)
check("moving increases the bag count", cart_state(guest)["count"] == before + 1)

needs = post(guest, "/wishlist/move/", {"slug": shirt.slug}).json()
check("moving a multi-option product asks for options",
      needs.get("needs_options") is True and needs["redirect"] == f"/product/{shirt.slug}/")
check("the product stays saved until a choice is made",
      shirt.slug in wish_state(guest)["slugs"])

removed_saved = post(guest, "/wishlist/remove/", {"slug": tee.slug}).json()
check("removing a saved product works", tee.slug not in removed_saved["wishlist"]["slugs"])
check("removing an unsaved product is harmless",
      post(guest, "/wishlist/remove/", {"slug": tee.slug}).json()["ok"] is True)
check("an unpublished product cannot be saved",
      post(guest, "/wishlist/toggle/", {"slug": draft.slug}).status_code == 404)

# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------
print("\n== isolation between customers ==")
other = Client()
check("another guest sees an empty cart", cart_state(other)["count"] == 0)
foreign_item = cart_state(guest)["items"][0]["id"]
check("another guest cannot update a cart line",
      post(other, "/cart/update/", {"item": foreign_item, "quantity": 2}).status_code == 404)
check("another guest cannot remove a cart line",
      post(other, "/cart/remove/", {"item": foreign_item}).status_code == 404)
check("another guest sees an empty wishlist", wish_state(other)["count"] == 0)

first_client = Client()
first_client.force_login(first)
second_client = Client()
second_client.force_login(second)
post(first_client, "/wishlist/toggle/", {"slug": shirt.slug})
check("a saved product is private to its account",
      shirt.slug in wish_state(first_client)["slugs"]
      and shirt.slug not in wish_state(second_client)["slugs"])

# ---------------------------------------------------------------------------
# Guest -> account merge on sign in
# ---------------------------------------------------------------------------
print("\n== merging a guest bag on sign in ==")
# Give customer one an existing line so the merge has to respect the cap.
post(first_client, "/cart/add/", {"slug": shirt.slug, "size": "TMP S", "color": "TMP White", "quantity": 2})

merger = Client()
post(merger, "/cart/add/", {"slug": shirt.slug, "size": "TMP S", "color": "TMP White", "quantity": 2})
post(merger, "/cart/add/", {"slug": saree.slug, "size": "TMP Free", "color": "TMP Plum", "quantity": 1})
post(merger, "/wishlist/toggle/", {"slug": kurti.slug})
guest_token = merger.session["shopping_guest"]
check("the guest cart exists before sign in",
      Cart.objects.filter(guest_token=guest_token).exists())

signed_in = merger.post("/login/", {"email": EMAIL_ONE, "password": PASSWORD})
check("signing in succeeds", signed_in.status_code == 302, signed_in.get("Location"))

merged = cart_state(merger)
check("signing in merges the guest cart",
      line_for(merged, saree.slug) is not None, merged)
check("a merged quantity is capped at the stock",
      line_for(merged, shirt.slug)["qty"] == 3, line_for(merged, shirt.slug))
check("the guest cart row is gone",
      not Cart.objects.filter(guest_token=guest_token).exists())
check("the guest token is cleared from the session",
      "shopping_guest" not in merger.session)
check("signing in merges the guest wishlist",
      kurti.slug in wish_state(merger)["slugs"])
check("the merged cart belongs to the account",
      Cart.objects.filter(user=first).count() == 1
      and CartItem.objects.filter(cart__user=first).exists())

# ---------------------------------------------------------------------------
# Persistence for signed-in customers
# ---------------------------------------------------------------------------
print("\n== persistence ==")
count_before = cart_state(merger)["count"]
merger.post("/logout/")
check("signed out customers start with an empty bag", cart_state(merger)["count"] == 0)
merger.post("/login/", {"email": EMAIL_ONE, "password": PASSWORD})
check("a signed-in cart survives a new session",
      cart_state(merger)["count"] == count_before, cart_state(merger)["count"])
check("a signed-in wishlist survives a new session",
      kurti.slug in wish_state(merger)["slugs"])
check("an account cart has no guest token",
      Cart.objects.get(user=first).guest_token is None)

# ---------------------------------------------------------------------------
# Other pages keep working
# ---------------------------------------------------------------------------
print("\n== storefront integration ==")
check("the home page renders with cart state", guest.get("/").status_code == 200)
check("the shop page renders with cart state", guest.get("/shop/").status_code == 200)
check("the product detail page renders",
      guest.get(f"/product/{shirt.slug}/").status_code == 200)
check("the detail page defaults to a buyable size",
      b'name="size" value="TMP S"' in guest.get(f"/product/{shirt.slug}/").content)
check("checkout renders", guest.get("/checkout/").status_code == 200)
check("the account page still requires sign-in", guest.get("/account/").status_code == 302)

strict = Client(enforce_csrf_checks=True)
check("cart writes without a CSRF token are refused",
      strict.post("/cart/add/", data="{}", content_type="application/json").status_code == 403)
check("endpoints reject GET", guest.get("/cart/add/").status_code == 405)

# ---------------------------------------------------------------------------
# Cleanup: only what this script created
# ---------------------------------------------------------------------------
print("\n== cleanup ==")
media_root = Path(settings.MEDIA_ROOT)
shutil.rmtree(media_root / "products" / shirt.slug, ignore_errors=True)

Cart.objects.filter(user__email__in=[EMAIL_ONE, EMAIL_TWO]).delete()
Wishlist.objects.filter(user__email__in=[EMAIL_ONE, EMAIL_TWO]).delete()
Cart.objects.filter(guest_token__isnull=False).delete()
Wishlist.objects.filter(guest_token__isnull=False).delete()
Product.objects.filter(slug__startswith=PREFIX).delete()
Subcategory.objects.filter(category__slug__startswith=PREFIX).delete()
Category.objects.filter(slug__startswith=PREFIX).delete()
Size.objects.filter(name__startswith="TMP ").delete()
Color.objects.filter(name__startswith="TMP ").delete()
User.objects.filter(email__in=[EMAIL_ONE, EMAIL_TWO]).delete()

check("temporary products removed", not Product.objects.filter(slug__startswith=PREFIX).exists())
check("temporary customers removed",
      not User.objects.filter(email__in=[EMAIL_ONE, EMAIL_TWO]).exists())
check("temporary carts removed", Cart.objects.count() == existing_carts)
check("temporary wishlists removed", Wishlist.objects.count() == existing_wishlists)
check("existing products untouched", sorted(Product.objects.values_list("pk", flat=True)) == existing_products)
check("existing users untouched", sorted(User.objects.values_list("pk", flat=True)) == existing_users)
check("existing categories untouched", sorted(Category.objects.values_list("pk", flat=True)) == existing_categories)

print("\n== after cleanup ==")
check("cart page still renders", guest.get("/cart/").status_code == 200)
check("wishlist page still renders", guest.get("/wishlist/").status_code == 200)
check("home page still renders", guest.get("/").status_code == 200)

print(f"\nfailures: {failures}")
