"""Development checkout against the storefront's online variant stock."""

from decimal import Decimal
from uuid import uuid4

from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.db.models import Q, Sum
from django.http import Http404
from django.utils import timezone

from . import addresses, shopping
from .forms import ADDRESS_FIELDS, AddressForm
from .models import Order, OrderItem, OrderStatus, PaymentStatus, Product, ProductVariant
from .permissions import can_place_order


GUEST_ACCESS_KEY = "guest_order_access"
QUOTE_SALT = "store.checkout.quote"
PRE_DISPATCH_STATUSES = {OrderStatus.PENDING, OrderStatus.CONFIRMED}
UNPAID_STATUSES = {PaymentStatus.PENDING, PaymentStatus.FAILED}
NEXT_ORDER_STATUS = {
    OrderStatus.PENDING: OrderStatus.CONFIRMED,
    OrderStatus.CONFIRMED: OrderStatus.SHIPPED,
    OrderStatus.SHIPPED: OrderStatus.DELIVERED,
}


class OrderStatusConflict(Exception):
    """The requested status change cannot be applied."""


def placement_enabled():
    return settings.DEBUG and settings.DEVELOPMENT_ORDER_PLACEMENT


def visible_orders(request):
    """Account orders and guest orders belonging to this browser session."""
    ownership = Q(pk__in=[])
    if request.user.is_authenticated:
        ownership |= Q(customer=request.user)
    guest_access = request.session.get(GUEST_ACCESS_KEY)
    if guest_access:
        ownership |= Q(customer__isnull=True, guest_access_token=guest_access)
    return Order.objects.filter(ownership)


def can_cancel_order(order):
    """Basic eligibility for a checkout order whose online stock was deducted."""
    return (
        order.checkout_token is not None
        and order.order_status in PRE_DISPATCH_STATUSES
        and order.order_status in settings.ORDER_CANCELLATION_STATUSES
        and order.payment_status in UNPAID_STATUSES
    )


def _locked_order(queryset, order_number):
    order = queryset.select_for_update().filter(order_number=order_number).first()
    if order is None:
        raise Http404("Order not found")
    return order


def _restore_online_stock(order):
    quantities = dict(
        order.items.values("variant_id").annotate(total=Sum("quantity"))
        .order_by().values_list("variant_id", "total")
    )
    if not quantities or None in quantities:
        raise OrderStatusConflict("This order cannot be cancelled automatically because its original stock records are unavailable.")
    variants = list(
        ProductVariant.objects.select_for_update(no_key=True)
        .filter(pk__in=quantities).order_by("pk")
    )
    if len(variants) != len(quantities):
        raise OrderStatusConflict("This order cannot be cancelled automatically because its original stock records are unavailable.")

    stock_limit = connection.ops.integer_field_range("PositiveIntegerField")[1]
    restored_at = timezone.now()
    for variant in variants:
        variant.stock_quantity += quantities[variant.pk]
        if variant.stock_quantity > stock_limit:
            raise OrderStatusConflict("There is insufficient capacity to restore this order's online stock.")
        variant.updated_at = restored_at
    ProductVariant.objects.bulk_update(variants, ["stock_quantity", "updated_at"])


def _apply_order_status(order, new_status):
    """Apply the transition while the caller holds the order row lock."""
    if order.order_status == new_status:
        return order
    if new_status == OrderStatus.CANCELLED:
        if not can_cancel_order(order):
            raise OrderStatusConflict("This order is not eligible for cancellation.")
        _restore_online_stock(order)
    elif NEXT_ORDER_STATUS.get(order.order_status) != new_status:
        raise OrderStatusConflict("This order cannot move to the requested status.")
    order.order_status = new_status
    order.save(update_fields=["order_status", "updated_at"])
    return order


@transaction.atomic
def cancel_order(request, order_number):
    """Cancel an order owned by the requesting account or guest session."""
    order = _locked_order(visible_orders(request), order_number)
    return _apply_order_status(order, OrderStatus.CANCELLED)


@transaction.atomic
def transition_order_status(order_number, new_status, *, actor):
    """Change fulfilment status on behalf of an actor with order change permission."""
    if not actor.has_perm("store.change_order"):
        raise PermissionDenied
    if new_status not in OrderStatus.values:
        raise OrderStatusConflict("Unknown order status.")
    order = _locked_order(Order.objects.all(), order_number)
    return _apply_order_status(order, new_status)


def checkout_quote(request, cart):
    """Bind a one-use submission ID to the items and prices shown in checkout."""
    if not cart["items"] or not placement_enabled():
        return ""
    if not request.user.is_authenticated and not request.session.get(GUEST_ACCESS_KEY):
        request.session[GUEST_ACCESS_KEY] = uuid4().hex
    return signing.dumps(
        {
            "token": uuid4().hex,
            "cart": cart["cart_id"],
            "lines": sorted(
                [item["id"], item["qty"], item["price"], item["mrp"]]
                for item in cart["items"]
            ),
        },
        salt=QUOTE_SALT,
        compress=True,
    )


def delivery_details(request, choice, address_form):
    """Validate either the submitted address or an address owned by the account."""
    address = None
    if choice != "new":
        address = addresses.get_address(request.user, choice)
        if address is None:
            raise Http404("Address not found")
        address_form = AddressForm({field: getattr(address, field) for field in ADDRESS_FIELDS})
    if not address_form.is_valid():
        raise shopping.ShoppingError("Check the delivery address below.")
    return address_form.cleaned_data, address


@transaction.atomic
def place_order(request, signed_quote, contact_form, choice, address_form, save_address):
    if not placement_enabled():
        raise shopping.ShoppingError("Order placement is disabled in this environment.", status=403)
    user = request.user
    if user.is_authenticated and not can_place_order(user):
        raise shopping.ShoppingError("Verify your email before placing an order.", status=403)

    try:
        quote = signing.loads(signed_quote, salt=QUOTE_SALT)
    except signing.BadSignature:
        raise shopping.ShoppingError("Review your bag and try placing the order again.", status=409)

    cart = shopping.get_cart(request, lock=True)
    previous = visible_orders(request).filter(checkout_token=quote["token"]).first()
    if previous is not None:
        return previous
    if cart is None or cart.pk != quote["cart"]:
        raise shopping.ShoppingError("Your bag has changed. Review it before placing an order.", status=409)

    guest_access = None if user.is_authenticated else request.session.get(GUEST_ACCESS_KEY)
    if not user.is_authenticated and not guest_access:
        raise shopping.ShoppingError("Your checkout session expired. Review your bag and try again.", status=409)

    valid_contact = contact_form.is_valid()
    delivery, _ = delivery_details(request, choice, address_form)
    if not valid_contact:
        raise shopping.ShoppingError("Check your contact email and phone number.")

    lines = list(cart.items.select_related("size", "color").order_by("pk"))
    if not lines:
        raise shopping.ShoppingError("Your bag is empty.", status=409)

    product_ids = {line.product_id for line in lines}
    products = {
        product.pk: product
        for product in Product.objects.select_for_update(no_key=True).filter(pk__in=product_ids).order_by("pk")
    }
    variants = {
        (variant.product_id, variant.size_id, variant.color_id): variant
        for variant in ProductVariant.objects.select_for_update(no_key=True)
        .filter(product_id__in=product_ids).order_by("pk")
    }

    subtotal = discount = Decimal("0.00")
    current_quote = []
    items = []
    stock_updates = []
    for line in lines:
        product = products.get(line.product_id)
        if product is None or not product.is_published:
            raise shopping.ShoppingError("An item in your bag is no longer available.", status=409)
        variant = variants.get((line.product_id, line.size_id, line.color_id))
        if variant is None or not 0 < line.quantity <= variant.stock_quantity:
            raise shopping.ShoppingError(f"Insufficient stock for {product.name}. Update your bag and try again.", status=409)
        price = product.selling_price
        original = product.original_price
        if not (price.is_finite() and original.is_finite() and Decimal("0.01") <= price <= original):
            raise shopping.ShoppingError(f"The price for {product.name} is unavailable.", status=409)

        current_quote.append([line.pk, line.quantity, str(price), str(original)])
        subtotal += original * line.quantity
        discount += (original - price) * line.quantity
        items.append(OrderItem(
            product=product,
            variant=variant,
            product_name=product.name,
            sku=variant.sku,
            size=line.size.name if line.size_id else "",
            color=line.color.name if line.color_id else "",
            quantity=line.quantity,
            unit_price=price,
        ))
        variant.stock_quantity -= line.quantity
        variant.updated_at = timezone.now()
        stock_updates.append(variant)

    if quote["lines"] != current_quote:
        raise shopping.ShoppingError("Your bag or its prices changed. Review the updated total and try again.", status=409)

    if save_address and choice == "new" and user.is_authenticated:
        addresses.lock_account(user)
        addresses.save_address(user, address_form)

    order = Order.objects.create(
        customer=user if user.is_authenticated else None,
        guest_access_token=guest_access,
        checkout_token=quote["token"],
        customer_name=(user.get_full_name() if user.is_authenticated else "") or delivery["full_name"],
        customer_email=contact_form.cleaned_data["email"],
        customer_phone=contact_form.cleaned_data["phone"],
        delivery_name=delivery["full_name"],
        delivery_phone=delivery["phone_number"],
        delivery_line1=delivery["line1"],
        delivery_line2=delivery["line2"],
        delivery_locality=delivery["locality"],
        delivery_city=delivery["city"],
        delivery_state=delivery["state"],
        delivery_pincode=delivery["pincode"],
        subtotal=subtotal,
        discount=discount,
    )
    for item in items:
        item.order = order
    OrderItem.objects.bulk_create(items)
    ProductVariant.objects.bulk_update(stock_updates, ["stock_quantity", "updated_at"])
    cart.items.all().delete()
    return order
