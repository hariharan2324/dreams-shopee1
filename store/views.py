"""Views for the Dream's Shopee storefront.

Products, categories and facets are read from PostgreSQL through
``store.catalogue``. Accounts use Django's authentication system with the
custom email-based user model. Cart and wishlist state lives in PostgreSQL via
``store.shopping``; the JSON endpoints below are what ``store.js`` calls.
"""

import json
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from . import addresses, catalogue, content, data, orders, reset_limits, shopping, verification
from .forms import (
    ADDRESS_FIELDS,
    AddressForm,
    CheckoutContactForm,
    LoginForm,
    PasswordResetRequestForm,
    RegisterForm,
    SetNewPasswordForm,
)
from .permissions import can_place_order

logger = logging.getLogger(__name__)

PAGE_SIZE = 9


def _remove_param(request, key, value=None):
    """URL that drops one filter (or one value of a multi-value filter)."""
    params = request.GET.copy()
    params.pop("page", None)
    if value is None:
        params.pop(key, None)
    else:
        remaining = [item for item in params.getlist(key) if item != value]
        if remaining:
            params.setlist(key, remaining)
        else:
            params.pop(key, None)
    querystring = params.urlencode()
    return f"?{querystring}" if querystring else request.path


def _base_context(**extra):
    context = {
        "page": "home",
        "store_settings": data.STORE,
    }
    context.update(extra)
    return context


def home(request):
    return render(
        request,
        "store/pages/home.html",
        _base_context(
            page="home",
            hero=data.BANNERS[0],
            promo_banner=data.BANNERS[1],
            categories=catalogue.categories(),
            category_counts=catalogue.category_counts(),
            new_arrivals=catalogue.new_arrivals(limit=4),
            sale_items=catalogue.sale_products(limit=3),
        ),
    )


def _shop_context(request, **extra):
    context = _base_context(page="shop", **extra)
    context["sort_options"] = catalogue.SORT_OPTIONS
    return context


def product_list(request, category=None, subcategory=None, mode=None):
    category_obj = catalogue.get_category(category) if category else None
    if category and category_obj is None:
        raise Http404("Category not found")

    subcategory_obj = catalogue.get_subcategory(subcategory, category) if subcategory else None
    if subcategory and subcategory_obj is None:
        raise Http404("Collection not found")
    if subcategory_obj and category_obj is None:
        category_obj = catalogue.get_category(subcategory_obj["category"])

    query = request.GET.get("q", "").strip()
    sizes = request.GET.getlist("size")
    colors = request.GET.getlist("color")
    price_min = request.GET.get("min") or None
    price_max = request.GET.get("max") or None
    on_sale = request.GET.get("sale") == "1" or mode == "sale"
    new_only = request.GET.get("new") == "1" or mode == "new"
    sort = request.GET.get("sort", "newest")

    try:
        price_min = int(price_min) if price_min else None
    except ValueError:
        price_min = None
    try:
        price_max = int(price_max) if price_max else None
    except ValueError:
        price_max = None

    items = catalogue.filter_products(
        category=category,
        subcategory=subcategory,
        query=query,
        sizes=sizes,
        colors=colors,
        price_min=price_min,
        price_max=price_max,
        on_sale=on_sale,
        new_only=new_only,
    )

    # Facets are built from the unfiltered scope so the options stay stable.
    scope = catalogue.filter_products(category=category, subcategory=subcategory)
    items = catalogue.sort_products(
        items, sort if sort in catalogue.SORT_KEYS else "newest"
    )

    paginator = Paginator(items, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    products = [catalogue.product_payload(product) for product in page_obj.object_list]

    params = request.GET.copy()
    params.pop("page", None)
    querystring = params.urlencode()

    if mode == "new":
        heading, intro = "New arrivals", "Fresh cuts and festive pieces, added this month."
    elif mode == "sale":
        heading, intro = "Sale", "Discounted styles from the shop floor — while stocks last."
    elif subcategory_obj:
        heading, intro = (
            f"{subcategory_obj['name']} for {category_obj['name'].lower()}",
            f"Shop our {subcategory_obj['name'].lower()} collection at Dream's Shopee.",
        )
    elif category_obj:
        heading, intro = (
            f"{category_obj['name']}'s collection",
            category_obj["blurb"] + ".",
        )
    elif query:
        heading, intro = f"Results for “{query}”", f"{paginator.count} matching pieces."
    else:
        heading, intro = "All products", "The full Dream's Shopee collection, in one place."

    crumbs = [{"label": "Home", "url": "/"}, {"label": "Shop", "url": "/shop/"}]
    if category_obj:
        crumbs.append({"label": category_obj["name"], "url": f"/shop/{category_obj['slug']}/"})
    if subcategory_obj:
        crumbs.append(
            {"label": subcategory_obj["name"], "url": f"/shop/{category_obj['slug']}/{subcategory_obj['slug']}/"}
        )

    active_filters = []
    if query:
        active_filters.append({"label": f"“{query}”", "url": _remove_param(request, "q")})
    for size in sizes:
        active_filters.append({"label": f"Size {size}", "url": _remove_param(request, "size", size)})
    for color in colors:
        active_filters.append({"label": color, "url": _remove_param(request, "color", color)})
    if price_min:
        active_filters.append({"label": f"From ₹{price_min}", "url": _remove_param(request, "min")})
    if price_max:
        active_filters.append({"label": f"Up to ₹{price_max}", "url": _remove_param(request, "max")})

    return render(
        request,
        "store/pages/shop.html",
        _shop_context(
            request,
            heading=heading,
            intro=intro,
            page_obj=page_obj,
            products=products,
            total_count=paginator.count,
            crumbs=crumbs,
            category=category_obj,
            subcategory=subcategory_obj,
            mode=mode,
            categories=catalogue.categories(),
            category_subcategories=catalogue.subcategories(category),
            all_subcategories=catalogue.subcategories(),
            available_sizes=catalogue.sizes_in(scope),
            available_colors=catalogue.colors_in(scope),
            selected_sizes=sizes,
            selected_colors=colors,
            query=query,
            price_min=price_min,
            price_max=price_max,
            on_sale=on_sale,
            new_only=new_only,
            sort=sort,
            querystring=querystring,
            active_filters=active_filters,
            filter_count=len(active_filters),
            min_price=0,
            max_price=6000,
        ),
    )


def product_detail(request, slug):
    product = catalogue.get_product(slug)
    if product is None:
        raise Http404("Product not found")

    crumbs = [
        {"label": "Home", "url": "/"},
        {"label": "Shop", "url": "/shop/"},
        {
            "label": product["category_name"],
            "url": f"/shop/{product['category']}/",
        },
    ]
    if product["subcategory"]:
        crumbs.append(
            {
                "label": product["subcategory_name"],
                "url": (
                    f"/shop/{product['category']}/{product['subcategory']}/"
                ),
            }
        )
    crumbs.append(
        {"label": product["name"], "url": f"/product/{product['slug']}/"}
    )

    return render(
        request,
        "store/pages/product_detail.html",
        _base_context(
            page="shop",
            product=product,
            related=catalogue.related_products(product),
            crumbs=crumbs,
        ),
    )


def cart(request):
    return render(
        request,
        "store/pages/cart.html",
        _base_context(page="cart", crumbs=[{"label": "Home", "url": "/"}, {"label": "Cart", "url": "/cart/"}]),
    )


def wishlist(request):
    return render(
        request,
        "store/pages/wishlist.html",
        _base_context(
            page="wishlist",
            crumbs=[{"label": "Home", "url": "/"}, {"label": "Wishlist", "url": "/wishlist/"}],
        ),
    )


# ---------------------------------------------------------------------------
# Cart and wishlist JSON endpoints
# ---------------------------------------------------------------------------

def _json_body(request):
    """Read a JSON (or plain form) request body into a dict."""
    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            payload = {}
        return payload if isinstance(payload, dict) else {}
    return request.POST


def _shopping_state(request, **extra):
    """The customer's full cart and wishlist after a change."""
    body = {
        "ok": True,
        "cart": shopping.cart_payload(request),
        "wishlist": shopping.wishlist_payload(request),
    }
    body.update(extra)
    return JsonResponse(body)


def _unavailable():
    return JsonResponse(
        {"ok": False, "error": "That product is no longer available."}, status=404
    )


def _requested_product(request):
    payload = _json_body(request)
    return shopping.published_product(str(payload.get("slug", ""))), payload


@require_POST
def cart_add(request):
    product, payload = _requested_product(request)
    if product is None:
        return _unavailable()
    try:
        shopping.add_to_cart(
            request,
            product,
            size_name=str(payload.get("size") or ""),
            color_name=str(payload.get("color") or ""),
            quantity=payload.get("quantity", 1),
        )
    except shopping.ShoppingError as error:
        return JsonResponse({"ok": False, "error": error.message}, status=error.status)
    return _shopping_state(request, message=f"{product.name} added to your bag")


@require_POST
def cart_update(request):
    payload = _json_body(request)
    try:
        shopping.set_quantity(request, payload.get("item"), payload.get("quantity", 1))
    except shopping.ShoppingError as error:
        return JsonResponse({"ok": False, "error": error.message}, status=error.status)
    return _shopping_state(request, message="Your bag is updated")


@require_POST
def cart_remove(request):
    payload = _json_body(request)
    try:
        shopping.remove_item(request, payload.get("item"))
    except shopping.ShoppingError as error:
        return JsonResponse({"ok": False, "error": error.message}, status=error.status)
    return _shopping_state(request, message="Removed from your bag")


@require_POST
def wishlist_toggle(request):
    product, _ = _requested_product(request)
    if product is None:
        return _unavailable()
    saved = shopping.toggle_wishlist(request, product)
    message = (
        f"{product.name} saved to your wishlist"
        if saved
        else f"{product.name} removed from your wishlist"
    )
    return _shopping_state(request, saved=saved, message=message)


@require_POST
def wishlist_remove(request):
    product, _ = _requested_product(request)
    if product is None:
        return _unavailable()
    shopping.remove_from_wishlist(request, product)
    return _shopping_state(request, message="Removed from your wishlist")


@require_POST
def wishlist_move(request):
    product, payload = _requested_product(request)
    if product is None:
        return _unavailable()
    try:
        shopping.move_to_cart(request, product, quantity=payload.get("quantity", 1))
    except shopping.NeedsOptions as error:
        return JsonResponse(
            {
                "ok": False,
                "needs_options": True,
                "redirect": error.redirect,
                "error": error.message,
                "cart": shopping.cart_payload(request),
                "wishlist": shopping.wishlist_payload(request),
            }
        )
    except shopping.ShoppingError as error:
        return JsonResponse({"ok": False, "error": error.message}, status=error.status)
    return _shopping_state(request, message=f"{product.name} moved to your bag")


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def checkout(request):
    user = request.user
    signed_in = user.is_authenticated
    if signed_in and not can_place_order(user):
        return redirect(f"{reverse('account')}?verification=required")

    context = addresses.checkout_context(request)
    address_form = AddressForm(initial=context.pop("address_values"))
    contact_form = CheckoutContactForm(initial={
        "email": user.email if signed_in else "",
        "phone": user.phone_number if signed_in else "",
    })
    error = None
    save_address = False
    if request.method == "POST":
        contact_form = CheckoutContactForm(request.POST)
        choice = request.POST.get("address_choice", "new")
        context["address_choice"] = choice
        save_address = signed_in and request.POST.get("save_address") == "on" and choice == "new"
        if choice == "new":
            address_form = AddressForm(request.POST)
        try:
            if request.POST.get("action") == "place_order":
                order = orders.place_order(
                    request, request.POST.get("quote", ""), contact_form,
                    choice, address_form, save_address,
                )
                return redirect(f"{reverse('order_confirmation')}?order={order.order_number}")

            delivery, address = orders.delivery_details(request, choice, address_form)
            if save_address:
                with transaction.atomic():
                    addresses.lock_account(user)
                    address = addresses.save_address(user, address_form)
                addresses.remember_choice(request, address=address)
            elif choice == "new":
                addresses.remember_choice(request, fields={field: delivery[field] for field in ADDRESS_FIELDS})
            else:
                addresses.remember_choice(request, address=address)
            request.session["checkout_address_confirmation"] = True
            return redirect("checkout")
        except shopping.ShoppingError as exc:
            error = exc

    cart_state = shopping.cart_payload(request)
    address_confirmed = request.method == "GET" and request.session.pop("checkout_address_confirmation", False)
    return render(
        request,
        "store/pages/checkout.html",
        _base_context(
            page="cart",
            contact_form=contact_form,
            address_form=address_form,
            checkout_error=error.message if error else "",
            address_confirmed=address_confirmed,
            save_address=save_address,
            order_placement_enabled=orders.placement_enabled(),
            quote=orders.checkout_quote(request, cart_state),
            cart_state=cart_state,
            crumbs=[{"label": "Home", "url": "/"}, {"label": "Cart", "url": "/cart/"}, {"label": "Checkout", "url": "/checkout/"}],
            **context,
        ),
        status=error.status if error else 200,
    )


@never_cache
def order_confirmation(request):
    order = _visible_order(request, request.GET.get("order", ""))
    if order is None:
        raise Http404("Order not found")
    return render(
        request,
        "store/pages/order_confirmation.html",
        _base_context(page="cart", order=order),
    )


def _safe_next(request):
    """Only redirect back to a URL on this site."""
    candidate = request.POST.get("next") or request.GET.get("next") or ""
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return None


def login_page(request):
    if request.user.is_authenticated:
        return redirect("account")

    form = LoginForm(request.POST or None, request=request)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        if not form.cleaned_data.get("remember"):
            # Session ends when the browser closes unless "Keep me signed in".
            request.session.set_expiry(0)
        return redirect(_safe_next(request) or "account")

    return render(
        request,
        "store/pages/login.html",
        _base_context(page="account", form=form, next_url=request.GET.get("next", "")),
    )


@require_POST
def logout_page(request):
    logout(request)
    return redirect("home")


def register_page(request):
    if request.user.is_authenticated:
        return redirect("account")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        try:
            verification.send_verification_email(user, request)
        except Exception:  # A mail outage must not lose a new account.
            logger.exception("Could not send the verification email to %s", user.email)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("account")

    return render(
        request,
        "store/pages/register.html",
        _base_context(page="account", form=form),
    )


def verify_email(request, token):
    status, user = verification.read_token(token)
    if status == "valid" and not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        status = "verified"
    elif status == "valid":
        status = "already"  # The link worked before; say so instead of failing.

    return render(
        request,
        "store/pages/verify_email.html",
        _base_context(
            page="account",
            status=status,
            email=user.email if user else "",
        ),
    )


@login_required
@require_POST
def resend_verification(request):
    user = request.user
    if user.email_verified:
        return redirect(f"{reverse('account')}?verification=already")

    wait = verification.resend_blocked_for(user)
    if wait:
        return redirect(f"{reverse('account')}?verification=limited&wait={wait}")

    verification.send_verification_email(user, request)
    verification.note_verification_sent(user)
    return redirect(f"{reverse('account')}?verification=sent")


@login_required
def account(request):
    return _account_page(request, request.GET.get("tab", "profile"))


def _account_page(request, active_tab, address_form=None, editing=False):
    user = request.user
    customer_orders = user.orders.prefetch_related("items") if active_tab == "orders" else None
    customer = {
        "name": user.get_full_name() or user.email,
        "first_name": user.first_name or user.email.split("@")[0],
        "email": user.email,
        "phone": user.phone_number or "Not added yet",
        "member_since": user.date_joined.strftime("%B %Y"),
        "addresses": addresses.saved_addresses(user),
        "email_verified": user.email_verified,
    }
    return render(
        request,
        "store/pages/account.html",
        _base_context(
            page="account",
            customer=customer,
            orders=customer_orders,
            cancellable_order_ids={
                order.pk for order in customer_orders if orders.can_cancel_order(order)
            } if customer_orders is not None else set(),
            order_count=user.orders.count() if active_tab != "orders" else None,
            active_tab=active_tab,
            address_form=address_form,
            editing_address=editing,
            verification_notice=request.GET.get("verification", ""),
            verification_wait=request.GET.get("wait", ""),
            resend_wait=0 if user.email_verified else verification.resend_blocked_for(user),
        ),
        status=400 if address_form is not None and address_form.errors else 200,
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def address_editor(request, pk=None):
    user = request.user
    if request.method == "POST":
        addresses.lock_account(user)
    address = None
    if pk is not None:
        address = addresses.get_address(user, pk)
        if address is None:
            raise Http404("Address not found")
    form = AddressForm(request.POST if request.method == "POST" else None, instance=address)
    if request.method == "POST" and form.is_valid():
        addresses.save_address(user, form)
        return redirect(f"{reverse('account')}?tab=addresses")
    return _account_page(request, "addresses", address_form=form, editing=address is not None)


@login_required
@require_POST
@transaction.atomic
def address_action(request, pk, action):
    user = request.user
    addresses.lock_account(user)
    address = addresses.get_address(user, pk)
    if address is None:
        raise Http404("Address not found")
    if action == "delete":
        addresses.delete_address(user, address)
    else:
        addresses.set_default(address)
    return redirect(f"{reverse('account')}?tab=addresses")


class PasswordResetRequestView(auth_views.PasswordResetView):
    """Ask for the account email and send a one-time reset link."""

    form_class = PasswordResetRequestForm
    template_name = "store/pages/password_reset.html"
    email_template_name = "store/emails/password_reset.txt"
    subject_template_name = "store/emails/password_reset_subject.txt"
    html_email_template_name = "store/emails/password_reset.html"
    success_url = reverse_lazy("password_reset_done")
    extra_email_context = {"store": data.STORE}

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        self.extra_email_context = {
            "store": data.STORE,
            "site_url": settings.SITE_URL,
            "expires_in": verification.expiry_label(settings.PASSWORD_RESET_TIMEOUT),
        }
        if not reset_limits.blocked_for(email):
            super().form_valid(form)
            reset_limits.note_request(email)
        # Throttled requests look exactly like successful ones, so the response
        # never reveals whether an address has an account.
        return redirect(self.get_success_url())


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "store/pages/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    """Set a new password from a valid, unused, unexpired link."""

    form_class = SetNewPasswordForm
    template_name = "store/pages/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "store/pages/password_reset_complete.html"


def _visible_order(request, number):
    if not number or len(number) > 40:
        return None
    return orders.visible_orders(request).filter(order_number=number).prefetch_related("items").first()


@never_cache
def track_order(request):
    number = request.GET.get("order", "").strip()
    return _track_order_page(request, number, _visible_order(request, number))


@never_cache
@require_POST
def cancel_order(request, order_number):
    try:
        orders.cancel_order(request, order_number)
    except orders.OrderStatusConflict as error:
        order = _visible_order(request, order_number)
        if order is None:
            raise Http404("Order not found")
        return _track_order_page(request, order_number, order, cancellation_error=str(error))
    return redirect(f"{reverse('track_order')}?{urlencode({'order': order_number})}")


def _track_order_page(request, number, order, cancellation_error=""):
    return render(
        request,
        "store/pages/track_order.html",
        _base_context(
            page="account",
            lookup=number,
            order=order,
            can_cancel=order is not None and orders.can_cancel_order(order),
            cancellation_error=cancellation_error,
            crumbs=[{"label": "Home", "url": "/"}, {"label": "Track order", "url": "/track-order/"}],
        ),
        status=409 if cancellation_error else 404 if number and order is None else 200,
    )


def contact(request):
    return render(
        request,
        "store/pages/contact.html",
        _base_context(
            page="contact",
            contact=content.CONTACT,
            sent=request.GET.get("sent") == "1",
            crumbs=[{"label": "Home", "url": "/"}, {"label": "Contact", "url": "/contact/"}],
        ),
    )


def faq(request):
    return render(
        request,
        "store/pages/faq.html",
        _base_context(
            page="help",
            groups=content.FAQ_GROUPS,
            crumbs=[{"label": "Home", "url": "/"}, {"label": "FAQ", "url": "/faq/"}],
        ),
    )


def about(request):
    return render(
        request,
        "store/pages/about.html",
        _base_context(
            page="about",
            about=content.ABOUT,
            crumbs=[{"label": "Home", "url": "/"}, {"label": "About us", "url": "/about/"}],
        ),
    )


def policy(request, slug):
    page = content.POLICIES.get(slug)
    if page is None:
        raise Http404("Page not found")
    return render(
        request,
        "store/pages/policy.html",
        _base_context(
            page="help",
            policy=page,
            policy_slug=slug,
            policies=content.POLICIES,
            crumbs=[{"label": "Home", "url": "/"}, {"label": page["title"], "url": f"/{slug}/"}],
        ),
    )


def page_not_found(request, exception=None):
    return render(request, "store/pages/404.html", _base_context(page="home"), status=404)
