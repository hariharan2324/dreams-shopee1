"""Context shared by every page (header navigation, footer, store details).

The cart and wishlist payloads are embedded in ``base.html`` so the storefront
script can render the header counts and the cart page without an extra request.
Read-only: a page view never creates a cart or a session.
"""

from . import catalogue, data, shopping


def storefront(request):
    if request.resolver_match and request.resolver_match.namespace == "dashboard":
        return {}
    return {
        "nav_categories": catalogue.categories(),
        "nav_subcategories": catalogue.subcategories(),
        "store_info": data.STORE,
        "cart_state": shopping.cart_payload(request),
        "wishlist_state": shopping.wishlist_payload(request),
    }
