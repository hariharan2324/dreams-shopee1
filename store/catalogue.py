"""Database-backed catalogue queries for the storefront.

Every product, category and facet the customer site shows comes from here, so
the views never build querysets themselves and one module decides what
"published", "in stock" and "on sale" mean. Templates receive plain dicts.
"""

from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Q,
)
from django.urls import reverse

from .models import Category, Color, Product, Size, Subcategory

# Category cards need artwork. The Category model deliberately has no image
# field, so presentation maps a decorative static image by slug and the
# template falls back to a plain tile for anything unmapped.
CATEGORY_IMAGES = {
    "men": "store/img/category-men.webp",
    "women": "store/img/category-women.webp",
    "kids": "store/img/category-kids.webp",
}

# Keeps the home page cards in the order the shop itself uses.
CATEGORY_ORDER = ["men", "women", "kids"]

SORT_OPTIONS = [
    ("newest", "Newest first"),
    ("price-asc", "Price: low to high"),
    ("price-desc", "Price: high to low"),
    ("discount", "Biggest discount"),
    ("name", "Name A–Z"),
]

SORT_KEYS = {value for value, _ in SORT_OPTIONS}


# ---------------------------------------------------------------------------
# Base querysets
# ---------------------------------------------------------------------------

def published_products():
    """Published products with everything the cards and detail page read."""
    return (
        Product.objects.filter(is_published=True)
        .select_related("category", "subcategory")
        .prefetch_related(
            "images",
            "sizes",
            "colors",
            "variants__size",
            "variants__color",
        )
    )


def _percent_off(product):
    if (
        product.original_price
        and product.original_price > product.selling_price
        and product.original_price > 0
    ):
        return int(
            round(
                (product.original_price - product.selling_price)
                * 100
                / product.original_price
            )
        )
    return 0


# ---------------------------------------------------------------------------
# Turning a product row into what the templates expect
# ---------------------------------------------------------------------------

def product_payload(product):
    """A template-friendly dict for one product, with variant stock resolved."""
    variants = list(product.variants.all())
    has_variants = bool(variants)
    stock_total = sum(variant.stock_quantity for variant in variants)

    size_stock = {}
    color_stock = {}
    for variant in variants:
        if variant.size_id:
            name = variant.size.name
            size_stock[name] = size_stock.get(name, 0) + variant.stock_quantity
        if variant.color_id:
            name = variant.color.name
            color_stock[name] = color_stock.get(name, 0) + variant.stock_quantity

    sizes = list(product.sizes.all())
    colors = list(product.colors.all())

    # A variant may name a size or colour the product does not tick; still show
    # it rather than hiding a buyable combination.
    known_sizes = {size.name for size in sizes}
    for variant in variants:
        if variant.size_id and variant.size.name not in known_sizes:
            known_sizes.add(variant.size.name)
            sizes.append(variant.size)
    known_colors = {color.name for color in colors}
    for variant in variants:
        if variant.color_id and variant.color.name not in known_colors:
            known_colors.add(variant.color.name)
            colors.append(variant.color)

    size_options = [
        {
            "name": size.name,
            "available": size_stock.get(size.name, 0) > 0,
            "stock": size_stock.get(size.name, 0),
        }
        for size in sizes
    ]
    color_options = [
        {
            "name": color.name,
            "hex": color.hex_code or "#e5dcd4",
            "available": color_stock.get(color.name, 0) > 0,
            "stock": color_stock.get(color.name, 0),
        }
        for color in colors
    ]

    images = [
        {
            "url": image.image.url,
            "alt": image.alt_text or product.name,
        }
        for image in product.images.all()
        if image.image
    ]

    if variants:
        buyable = next(
            (variant for variant in variants if variant.stock_quantity > 0), variants[0]
        )
        quick_add = {
            "size": buyable.size.name if buyable.size_id else "",
            "color": buyable.color.name if buyable.color_id else "",
        }
    else:
        quick_add = {
            "size": sizes[0].name if sizes else "",
            "color": color_options[0]["name"] if color_options else "",
        }

    on_sale = bool(product.is_on_sale)
    percent = _percent_off(product) if on_sale else 0

    return {
        "pk": product.pk,
        "slug": product.slug,
        "name": product.name,
        "sku": product.sku,
        "description": product.description,
        "fabric": product.fabric,
        "care_instructions": product.care_instructions,
        "price": product.original_price,
        "selling_price": product.selling_price,
        "savings": product.original_price - product.selling_price,
        "offer_percent": percent,
        "is_on_sale": on_sale,
        "is_new": product.is_new_arrival,
        "category": product.category.slug,
        "category_name": product.category.name,
        "subcategory": product.subcategory.slug if product.subcategory else "",
        "subcategory_name": product.subcategory.name if product.subcategory else "",
        "images": images,
        "primary_image_url": images[0]["url"] if images else "",
        "sizes": [size.name for size in sizes],
        "size_options": size_options,
        "color_options": color_options,
        # A real, buyable choice for the first render and for quick adds, so a
        # submission never describes a combination that has no stock line.
        "default_size": quick_add["size"],
        "default_color": quick_add["color"],
        "quick_add": quick_add,
        "variants": [
            {
                "sku": variant.sku,
                "size": variant.size.name if variant.size else "",
                "color": variant.color.name if variant.color else "",
                "stock": variant.stock_quantity,
                "available": variant.stock_quantity > 0,
            }
            for variant in variants
        ],
        "has_variants": has_variants,
        "stock": stock_total,
        "in_stock": stock_total > 0,
        "low_stock": has_variants and 0 < stock_total <= 3,
        "created_at": product.created_at,
    }


def _payloads(queryset):
    return [product_payload(product) for product in queryset]


# ---------------------------------------------------------------------------
# Filtering and sorting
# ---------------------------------------------------------------------------

def filter_products(
    category=None,
    subcategory=None,
    query=None,
    sizes=None,
    colors=None,
    price_min=None,
    price_max=None,
    on_sale=False,
    new_only=False,
):
    """Published products matching the shop filters, as a queryset."""
    items = published_products()

    if category:
        items = items.filter(category__slug=category)
    if subcategory:
        items = items.filter(subcategory__slug=subcategory)

    if query:
        items = items.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(fabric__icontains=query)
            | Q(sku__icontains=query)
            | Q(category__name__icontains=query)
            | Q(subcategory__name__icontains=query)
        )

    if sizes:
        items = items.filter(
            Q(sizes__name__in=sizes) | Q(variants__size__name__in=sizes)
        ).distinct()
    if colors:
        items = items.filter(
            Q(colors__name__in=colors) | Q(variants__color__name__in=colors)
        ).distinct()

    if price_min is not None:
        items = items.filter(selling_price__gte=price_min)
    if price_max is not None:
        items = items.filter(selling_price__lte=price_max)
    if on_sale:
        items = items.filter(is_on_sale=True)
    if new_only:
        items = items.filter(is_new_arrival=True)

    return items


def sort_products(items, sort_key):
    """Order a queryset for one of the shop's sort options."""
    if sort_key == "price-asc":
        return items.order_by("selling_price", "name")
    if sort_key == "price-desc":
        return items.order_by("-selling_price", "name")
    if sort_key == "name":
        return items.order_by("name")
    if sort_key == "discount":
        return items.annotate(
            savings_amount=ExpressionWrapper(
                F("original_price") - F("selling_price"),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            )
        ).order_by("-savings_amount", "name")
    return items.order_by("-created_at", "name")


def new_arrivals(limit=8):
    return _payloads(
        sort_products(
            published_products().filter(is_new_arrival=True), "newest"
        )[:limit]
    )


def sale_products(limit=8):
    return _payloads(
        sort_products(published_products().filter(is_on_sale=True), "discount")[
            :limit
        ]
    )


def related_products(product, limit=4):
    items = published_products().exclude(pk=product["pk"])
    if product["subcategory"]:
        items = items.filter(
            Q(category__slug=product["category"])
            | Q(subcategory__slug=product["subcategory"])
        )
    else:
        items = items.filter(category__slug=product["category"])
    return _payloads(sort_products(items, "newest")[:limit])


def get_product(slug):
    """One published product by slug, or ``None`` (unpublished reads as missing)."""
    product = published_products().filter(slug=slug).first()
    return product_payload(product) if product else None


# ---------------------------------------------------------------------------
# Categories, subcategories and filter facets
# ---------------------------------------------------------------------------

def _ordered(categories):
    rank = {slug: index for index, slug in enumerate(CATEGORY_ORDER)}
    return sorted(
        categories,
        key=lambda category: (rank.get(category.slug, len(rank)), category.name),
    )


def categories():
    return [
        {
            "slug": category.slug,
            "name": category.name,
            "blurb": category.description,
            "image": CATEGORY_IMAGES.get(category.slug, ""),
            "image_url": category.image.url if category.image else "",
        }
        for category in _ordered(Category.objects.all())
    ]


def get_category(slug):
    for category in categories():
        if category["slug"] == slug:
            return category
    return None


def subcategories(category=None):
    items = Subcategory.objects.select_related("category")
    if category:
        items = items.filter(category__slug=category)
    return [
        {
            "slug": subcategory.slug,
            "name": subcategory.name,
            "category": subcategory.category.slug,
        }
        for subcategory in items
    ]


def get_subcategory(slug, category=None):
    for subcategory in subcategories(category):
        if subcategory["slug"] == slug:
            return subcategory
    return None


def category_counts():
    """Published product count per category slug, for the home page cards."""
    rows = (
        Category.objects.annotate(
            published=Count("products", filter=Q(products__is_published=True))
        )
        .values_list("slug", "published")
    )
    return dict(rows)


def sizes_in(items):
    """Names of every size offered inside a scope, in shop order."""
    return [
        size.name
        for size in Size.objects.filter(products__in=items)
        .distinct()
        .order_by("sort_order", "name")
    ]


def colors_in(items):
    """Swatches offered inside a scope, sorted by name."""
    colors = (
        Color.objects.filter(products__in=items).distinct().order_by("name")
    )
    return [{"name": color.name, "hex": color.hex_code or "#e5dcd4"} for color in colors]


def shop_url(category=None, subcategory=None):
    """Storefront URL for a category or subcategory dict."""
    if category and subcategory:
        return reverse(
            "shop_subcategory", args=[category["slug"], subcategory["slug"]]
        )
    if category:
        return reverse("shop_category", args=[category["slug"]])
    return reverse("shop")
