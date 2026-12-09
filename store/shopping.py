"""Cart and wishlist state, stored in PostgreSQL.

Guests keep their bag and saved items against an opaque token held in the Django
session; signing in merges that data into the account's own cart and wishlist.
Stock is validated against ``ProductVariant`` when a line is written or changed,
but it is never reserved or deducted — that belongs to order management.
"""

from decimal import Decimal
from uuid import uuid4

from django.db import transaction
from django.urls import reverse

from .models import Cart, CartItem, Product, Wishlist, WishlistItem

# Session key holding the opaque guest shopping token. It lives in the session
# *data* rather than in the session key itself, so it survives the key rotation
# that ``django.contrib.auth.login`` performs.
SESSION_TOKEN_KEY = "shopping_guest"

class ShoppingError(Exception):
    """A customer-facing reason an action was refused."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


class NeedsOptions(ShoppingError):
    """The product is in stock but the customer must choose a size or colour."""

    def __init__(self, product):
        super().__init__(
            f"Choose a size or colour for {product.name} first.", status=409
        )
        self.redirect = reverse("product_detail", args=[product.slug])


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _money(value):
    """Two-decimal string, so a payload is JSON-safe everywhere."""
    return str(Decimal(value).quantize(Decimal("0.01")))


def _names(value):
    return (value or "").strip() if isinstance(value, str) else ""


def _item_id(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ShoppingError("That item is not in your bag.", status=404)


def _quantity(value, minimum=1):
    try:
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError
        number = int(value)
    except (TypeError, ValueError):
        raise ShoppingError("Enter a whole number of items.")
    if number < minimum:
        raise ShoppingError("Choose a valid quantity.")
    return number

def guest_token(request, create=False):
    """The opaque token that ties a guest's cart to this browser session."""
    token = request.session.get(SESSION_TOKEN_KEY)
    if token is None and create:
        token = uuid4().hex
        request.session[SESSION_TOKEN_KEY] = token
    return token


def published_product(slug):
    """A published product with the relations cart logic reads, or ``None``."""
    return (
        Product.objects.filter(slug=slug, is_published=True)
        .prefetch_related(
            "images", "sizes", "colors", "variants__size", "variants__color"
        )
        .first()
    )


# ---------------------------------------------------------------------------
# Owners
# ---------------------------------------------------------------------------

def _load(request, model, create):
    if request.user.is_authenticated:
        if create:
            owner, _ = model.objects.get_or_create(user=request.user)
            return owner
        return model.objects.filter(user=request.user).first()

    token = guest_token(request, create=create)
    if not token:
        return None
    if create:
        owner, _ = model.objects.get_or_create(guest_token=token)
        return owner
    return model.objects.filter(guest_token=token).first()


def get_cart(request, create=False, lock=False):
    """The cart for this request's owner (account or guest session)."""
    cart = _load(request, Cart, create)
    if lock and cart is not None:
        return Cart.objects.select_for_update().filter(pk=cart.pk).first()
    return cart


def get_wishlist(request, create=False):
    """The wishlist for this request's owner (account or guest session)."""
    return _load(request, Wishlist, create)


# ---------------------------------------------------------------------------
# Variants, options and stock
# ---------------------------------------------------------------------------

def _option_maps(product):
    sizes = {size.name.casefold(): size for size in product.sizes.all()}
    colors = {color.name.casefold(): color for color in product.colors.all()}
    variants = list(product.variants.all())
    for variant in variants:
        if variant.size_id:
            sizes.setdefault(variant.size.name.casefold(), variant.size)
        if variant.color_id:
            colors.setdefault(variant.color.name.casefold(), variant.color)
    return sizes, colors, variants


def _pick_options(product, size_name, color_name):
    """Turn the submitted names into Size/Color rows offered by the product."""
    sizes, colors, variants = _option_maps(product)
    size = None
    if size_name:
        size = sizes.get(size_name.casefold())
        if size is None:
            raise ShoppingError(f"{product.name} is not available in that size.")
    color = None
    if color_name:
        color = colors.get(color_name.casefold())
        if color is None:
            raise ShoppingError(f"{product.name} is not available in that colour.")
    return size, color, variants


def variant_for(variants, size_id, color_id):
    """Find the exact stock row, including the variant with no options."""
    return next(
        (variant for variant in variants
         if variant.size_id == size_id and variant.color_id == color_id),
        None,
    )


def _line_stock(variants, size_id, color_id):
    variant = variant_for(variants, size_id, color_id)
    return variant.stock_quantity if variant else 0


def _option_names(product):
    available = [variant for variant in product.variants.all() if variant.stock_quantity > 0]
    if len(available) != 1:
        return None
    variant = available[0]
    return (
        variant.size.name if variant.size else "",
        variant.color.name if variant.color else "",
    )


def can_move_to_cart(product):
    """True when the saved product can go straight into the bag."""
    return _option_names(product) is not None


# ---------------------------------------------------------------------------
# Cart actions
# ---------------------------------------------------------------------------

@transaction.atomic
def add_to_cart(request, product, size_name="", color_name="", quantity=1):
    """Add a line only when the selected stock-tracked variant can cover it."""
    quantity = _quantity(quantity)
    cart = get_cart(request, create=True, lock=True)
    product = published_product(product.slug)
    if product is None:
        raise ShoppingError("That product is no longer available.", status=404)
    size, color, variants = _pick_options(product, size_name, color_name)
    variant = variant_for(variants, size.pk if size else None, color.pk if color else None)
    if variant is None and variants:
        raise ShoppingError("That size and colour combination is not available.")
    remaining = variant.stock_quantity if variant else 0
    if not remaining:
        raise ShoppingError(f"{product.name} is out of stock.")

    item = cart.items.filter(product=product, size=size, color=color).first()
    wanted = (item.quantity if item else 0) + quantity
    if wanted > remaining:
        raise ShoppingError(f"Only {remaining} of {product.name} available in that option.")

    if item is None:
        cart.items.create(product=product, size=size, color=color, quantity=wanted)
    else:
        item.quantity = wanted
        item.save(update_fields=["quantity", "updated_at"])
    return cart


@transaction.atomic
def set_quantity(request, item_id, quantity):
    """Set a cart line's quantity or remove it when the quantity is zero."""
    cart = get_cart(request, lock=True)
    if cart is None:
        raise ShoppingError("Your bag is empty.", status=404)
    item = cart.items.select_related("product").filter(pk=_item_id(item_id)).first()
    if item is None:
        raise ShoppingError("That item is not in your bag.", status=404)
    wanted = _quantity(quantity, minimum=0)
    if wanted == 0:
        item.delete()
        return None

    product = item.product
    if not product.is_published:
        raise ShoppingError(f"{product.name} is no longer available.")
    remaining = _line_stock(product.variants.all(), item.size_id, item.color_id)
    if not remaining:
        raise ShoppingError(f"{product.name} is out of stock.")
    if wanted > remaining:
        raise ShoppingError(f"Only {remaining} of {product.name} available in that option.")

    item.quantity = wanted
    item.save(update_fields=["quantity", "updated_at"])
    return item


@transaction.atomic
def remove_item(request, item_id):
    """Remove one line from the cart."""
    cart = get_cart(request, lock=True)
    if cart is None:
        raise ShoppingError("Your bag is empty.", status=404)
    item = cart.items.filter(pk=_item_id(item_id)).first()
    if item is None:
        raise ShoppingError("That item is not in your bag.", status=404)
    item.delete()


# ---------------------------------------------------------------------------
# Wishlist actions
# ---------------------------------------------------------------------------

def toggle_wishlist(request, product):
    """Save a product, or remove it when it is already saved. Returns ``True``
    when the product is now saved."""
    wishlist = get_wishlist(request, create=True)
    item = WishlistItem.objects.filter(wishlist=wishlist, product=product).first()
    if item is not None:
        item.delete()
        return False
    WishlistItem.objects.create(wishlist=wishlist, product=product)
    return True


def remove_from_wishlist(request, product):
    wishlist = get_wishlist(request)
    if wishlist is not None:
        WishlistItem.objects.filter(wishlist=wishlist, product=product).delete()


def move_to_cart(request, product, quantity=1):
    """Move a saved product into the cart, then unsave it."""
    if not any(variant.stock_quantity for variant in product.variants.all()):
        raise ShoppingError(f"{product.name} is out of stock.")
    options = _option_names(product)
    if options is None:
        raise NeedsOptions(product)
    size_name, color_name = options
    add_to_cart(
        request,
        product,
        size_name=size_name,
        color_name=color_name,
        quantity=quantity,
    )
    remove_from_wishlist(request, product)
    return product


# ---------------------------------------------------------------------------
# Sign-in merge
# ---------------------------------------------------------------------------

def _merge_cart_line(target, item):
    """Copy one guest line into the account cart, bounded by current stock."""
    product = item.product
    if not product.is_published:
        return
    remaining = _line_stock(product.variants.all(), item.size_id, item.color_id)
    if not remaining:
        return

    line = CartItem.objects.filter(
        cart=target, product=product, size=item.size, color=item.color
    ).first()
    current = line.quantity if line else 0
    wanted = min(current + item.quantity, remaining)
    if wanted < 1:
        return
    if line is None:
        CartItem.objects.create(
            cart=target, product=product, size=item.size, color=item.color, quantity=wanted
        )
    else:
        line.quantity = wanted
        line.save(update_fields=["quantity", "updated_at"])


@transaction.atomic
def merge_guest_into_account(request, user):
    """Fold this session's guest cart and wishlist into the account's own.

    Called from the ``user_logged_in`` signal. Quantities are capped at what is
    currently in stock; lines that can no longer be bought are dropped.
    """
    token = request.session.pop(SESSION_TOKEN_KEY, None) if request else None
    if not token:
        return

    guest_cart = Cart.objects.filter(guest_token=token).first()
    if guest_cart:
        cart, _ = Cart.objects.get_or_create(user=user)
        locked = {
            row.pk: row for row in Cart.objects.select_for_update()
            .filter(pk__in=[cart.pk, guest_cart.pk]).order_by("pk")
        }
        guest_cart = locked.get(guest_cart.pk)
        if guest_cart is not None:
            for item in guest_cart.items.select_related("product", "size", "color"):
                _merge_cart_line(locked[cart.pk], item)
            guest_cart.delete()

    guest_wishlist = Wishlist.objects.filter(guest_token=token).first()
    if guest_wishlist:
        wishlist, _ = Wishlist.objects.get_or_create(user=user)
        for item in guest_wishlist.items.all():
            WishlistItem.objects.get_or_create(wishlist=wishlist, product=item.product)
        guest_wishlist.delete()


# ---------------------------------------------------------------------------
# Payloads for the storefront
# ---------------------------------------------------------------------------

def cart_payload(request):
    """Everything the cart page, checkout summary and header badge need."""
    cart = get_cart(request)
    items = []
    count = 0
    subtotal = Decimal("0.00")
    savings = Decimal("0.00")

    if cart is not None:
        lines = cart.items.select_related("product", "size", "color").prefetch_related(
            "product__images", "product__variants"
        )
        for item in lines:
            product = item.product
            images = [image for image in product.images.all() if image.image]
            variants = list(product.variants.all())
            remaining = _line_stock(variants, item.size_id, item.color_id)
            available = product.is_published and 0 < item.quantity <= remaining
            price = product.selling_price
            mrp = product.original_price
            line_total = price * item.quantity

            if available:
                count += item.quantity
                subtotal += line_total
                if mrp > price:
                    savings += (mrp - price) * item.quantity

            items.append(
                {
                    "id": item.pk,
                    "key": str(item.pk),
                    "slug": product.slug,
                    "name": product.name,
                    "price": _money(price),
                    "mrp": _money(mrp),
                    "image": images[0].image.url if images else "",
                    "size": item.size.name if item.size else "",
                    "color": item.color.name if item.color else "",
                    "qty": item.quantity,
                    "line_total": _money(line_total),
                    "available": available,
                    "stock": remaining,
                    "max_quantity": remaining,
                }
            )

    return {
        "items": items,
        "cart_id": cart.pk if cart else None,
        "count": count,
        "original_subtotal": _money(subtotal + savings),
        "subtotal": _money(subtotal),
        "savings": _money(savings),
        "total": _money(subtotal),
    }


def wishlist_payload(request):
    """Saved products, in the order they were added, for the wishlist page."""
    wishlist = get_wishlist(request)
    items = []

    if wishlist is not None:
        saved = wishlist.items.select_related("product").prefetch_related(
            "product__images", "product__sizes", "product__colors", "product__variants"
        )
        for entry in saved:
            product = entry.product
            if not product.is_published:
                continue
            images = [image for image in product.images.all() if image.image]
            in_stock = any(variant.stock_quantity > 0 for variant in product.variants.all())
            items.append(
                {
                    "id": entry.pk,
                    "slug": product.slug,
                    "name": product.name,
                    "price": _money(product.selling_price),
                    "image": images[0].image.url if images else "",
                    "can_move": can_move_to_cart(product),
                    "in_stock": in_stock,
                    "url": reverse("product_detail", args=[product.slug]),
                }
            )

    return {
        "items": items,
        "count": len(items),
        "slugs": [item["slug"] for item in items],
    }
