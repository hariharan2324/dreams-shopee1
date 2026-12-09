"""Manual checks for the catalogue models, against the real PostgreSQL database.

Run with: python manage.py shell < scripts/catalogue_check.py
Everything happens inside one transaction that is rolled back at the end, so the
database is left untouched. Expected failures run in nested savepoints.
"""

import time
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from store.models import (
    Category,
    Color,
    Product,
    ProductImage,
    ProductVariant,
    Size,
    Subcategory,
)

failures = 0


def check(label, passed, detail=""):
    global failures
    if not passed:
        failures += 1
    suffix = f" — {detail}" if detail else ""
    print(f"{'PASS' if passed else 'FAIL'} | {label}{suffix}")
    return passed


def raises(label, error, action):
    """The action must fail with ``error``; it runs in its own savepoint."""
    try:
        with transaction.atomic():
            action()
    except error:
        check(label, True)
        return True
    except Exception as exc:  # noqa: BLE001 - report whatever came back
        check(label, False, f"wrong error {type(exc).__name__}: {exc}")
        return False
    check(label, False, "no error raised")
    return False


with transaction.atomic():
    print("== categories and subcategories ==")
    men = Category.objects.create(name="Men", slug="men", description="Everyday menswear.")
    women = Category.objects.create(name="Women", slug="women")
    home = Category.objects.create(name="Home", slug="home")
    shirts = Subcategory.objects.create(category=men, name="Shirts", slug="shirts")
    sarees = Subcategory.objects.create(category=women, name="Sarees", slug="sarees")
    check("category and subcategory created",
          men.products.count() == 0 and sarees.category == women)
    check("subcategory links back to its category",
          list(women.subcategories.values_list("slug", flat=True)) == ["sarees"])

    raises("duplicate category slug rejected", IntegrityError,
           lambda: Category.objects.create(name="Women's", slug="women"))
    raises("duplicate category name rejected", IntegrityError,
           lambda: Category.objects.create(name="Women", slug="women-2"))
    raises("duplicate subcategory slug in the same category rejected", IntegrityError,
           lambda: Subcategory.objects.create(category=women, name="Sarees again", slug="sarees"))
    other_sarees = Subcategory.objects.create(category=men, name="Ethnic", slug="sarees")
    check("the same subcategory slug is allowed under another category",
          other_sarees.category == men)

    print("\n== sizes and colours (optional for non-clothing) ==")
    small, medium, large = (Size.objects.create(name=n, sort_order=i) for i, n in enumerate(["S", "M", "L"]))
    free = Size.objects.create(name="Free Size", sort_order=10)
    maroon = Color.objects.create(name="Maroon", hex_code="#66224d")
    ivory = Color.objects.create(name="Ivory", hex_code="#fdf8f1")
    check("sizes order by sort_order", [s.name for s in Size.objects.all()][:1] == ["S"])
    raises("duplicate size name rejected", IntegrityError,
           lambda: Size.objects.create(name="S"))
    bad_hex = Color(name="Bad", hex_code="maroon")
    raises("invalid hex colour rejected", ValidationError, bad_hex.full_clean)

    print("\n== clothing product with images, sizes and colours ==")
    saree = Product(
        name="Banarasi Silk Saree",
        slug="banarasi-silk-saree",
        sku="DS-W-SAR-001",
        category=women,
        subcategory=sarees,
        description="Handwoven Banarasi silk with a gold zari border.",
        fabric="Pure silk with zari",
        care_instructions="Dry clean only. Store folded in muslin.",
        original_price=Decimal("5999.00"),
        selling_price=Decimal("4799.00"),
        is_new_arrival=True,
        is_on_sale=True,
    )
    saree.full_clean()
    saree.save()
    saree.sizes.set([free])
    saree.colors.set([maroon, ivory])
    check("product saved with timestamps",
          saree.created_at is not None and saree.updated_at is not None)
    check("prices stored as decimals",
          saree.selling_price == Decimal("4799.00") and isinstance(saree.selling_price, Decimal))
    check("sizes and colours linked", saree.sizes.count() == 1 and saree.colors.count() == 2)
    check("reverse relation from colour",
          list(ivory.products.values_list("slug", flat=True)) == ["banarasi-silk-saree"])

    detail_image = ProductImage.objects.create(
        product=saree, image="products/banarasi-silk-saree/detail.jpg",
        alt_text="Zari border detail", sort_order=1,
    )
    main_image = ProductImage.objects.create(
        product=saree, image="products/banarasi-silk-saree/main.jpg",
        alt_text="Saree on a model", sort_order=0,
    )
    check("multiple images attached", saree.images.count() == 2)
    check("images ordered by sort_order",
          list(saree.images.values_list("alt_text", flat=True)) == ["Saree on a model", "Zari border detail"])
    check("image keeps a generated upload path",
          str(main_image.image).startswith("products/banarasi-silk-saree/"))

    variant_maroon = ProductVariant(
        product=saree, size=free, color=maroon, sku="DS-W-SAR-001-MAR", stock_quantity=8
    )
    variant_maroon.full_clean()
    variant_maroon.save()
    variant_ivory = ProductVariant.objects.create(
        product=saree, size=free, color=ivory, sku="DS-W-SAR-001-IVR", stock_quantity=0
    )
    check("variants have their own SKUs and stock",
          saree.variants.count() == 2
          and variant_maroon.stock_quantity == 8
          and variant_ivory.stock_quantity == 0)
    check("variant string shows size and colour",
          str(variant_maroon) == "Banarasi Silk Saree (Free Size / Maroon)")
    check("variant timestamps set",
          variant_maroon.created_at is not None and variant_maroon.updated_at is not None)

    print("\n== non-clothing product without sizes or colours ==")
    candle = Product.objects.create(
        name="Sandalwood Candle",
        slug="sandalwood-candle",
        sku="DS-H-CAN-001",
        category=home,
        description="Hand-poured soy candle with a sandalwood scent.",
        original_price=Decimal("850.00"),
        selling_price=Decimal("850.00"),
    )
    check("non-clothing product has no sizes or colours",
          candle.sizes.count() == 0 and candle.colors.count() == 0)
    default_variant = ProductVariant(product=candle, sku="DS-H-CAN-001-STD", stock_quantity=25)
    default_variant.full_clean()
    default_variant.save()
    check("single default variant works without size or colour",
          default_variant.size is None and default_variant.color is None
          and candle.variants.count() == 1)
    check("variant string falls back to 'default'",
          str(default_variant) == "Sandalwood Candle (default)")

    plain = Product.objects.create(
        name="Gift Wrap",
        slug="gift-wrap",
        sku="DS-H-GFT-001",
        category=home,
        description="Recycled kraft paper with a cotton ribbon.",
        original_price=Decimal("99.00"),
        selling_price=Decimal("49.00"),
    )
    check("a product can exist without any variants", plain.variants.count() == 0)

    print("\n== prices ==")
    high = Product(
        name="Overpriced", slug="overpriced", sku="DS-X-001", category=home,
        description="x", original_price=Decimal("100.00"), selling_price=Decimal("150.00"),
    )
    raises("selling price above original price rejected by validation",
           ValidationError, high.full_clean)
    raises("selling price above original price rejected by the database",
           IntegrityError,
           lambda: Product.objects.create(
               name="Overpriced", slug="overpriced-db", sku="DS-X-002", category=home,
               description="x", original_price=Decimal("100.00"), selling_price=Decimal("150.00"),
           ))
    negative = Product(
        name="Negative", slug="negative", sku="DS-X-003", category=home,
        description="x", original_price=Decimal("-10.00"), selling_price=Decimal("10.00"),
    )
    raises("negative original price rejected by validation", ValidationError, negative.full_clean)
    raises("negative price rejected by the database", IntegrityError,
           lambda: Product.objects.filter(pk=saree.pk).update(original_price=Decimal("-1.00")))
    zero = Product(
        name="Zero", slug="zero", sku="DS-X-004", category=home,
        description="x", original_price=Decimal("10.00"), selling_price=Decimal("0.00"),
    )
    raises("zero selling price rejected by validation", ValidationError, zero.full_clean)
    raises("zero selling price rejected by the database", IntegrityError,
           lambda: Product.objects.filter(pk=saree.pk).update(selling_price=Decimal("0.00")))

    print("\n== stock ==")
    negative_stock = ProductVariant(
        product=saree, size=free, color=ivory, sku="DS-W-SAR-001-IVR2", stock_quantity=-5
    )
    raises("negative stock rejected by validation", ValidationError, negative_stock.full_clean)
    raises("negative stock rejected by the database", IntegrityError,
           lambda: ProductVariant.objects.filter(pk=variant_maroon.pk).update(stock_quantity=-1))
    check("stock survived the rejected writes",
          ProductVariant.objects.get(pk=variant_maroon.pk).stock_quantity == 8)

    print("\n== SKUs ==")
    duplicate = Product(
        name="Same SKU", slug="same-sku", sku="DS-W-SAR-001", category=home,
        description="x", original_price=Decimal("10.00"), selling_price=Decimal("10.00"),
    )
    raises("duplicate product SKU rejected by validation", ValidationError, duplicate.full_clean)
    raises("duplicate product SKU rejected by the database", IntegrityError,
           lambda: Product.objects.create(
               name="Same SKU", slug="same-sku-db", sku="DS-W-SAR-001", category=home,
               description="x", original_price=Decimal("10.00"), selling_price=Decimal("10.00"),
           ))
    raises("duplicate variant SKU rejected by validation", ValidationError,
           ProductVariant(
               product=candle, sku="DS-H-CAN-001-STD", stock_quantity=1,
           ).full_clean)
    raises("duplicate variant SKU rejected by the database", IntegrityError,
           lambda: ProductVariant.objects.create(
               product=candle, sku="DS-H-CAN-001-STD", stock_quantity=1,
           ))
    raises("a variant cannot reuse its product's SKU", ValidationError,
           ProductVariant(product=candle, sku="ds-h-can-001", stock_quantity=1).full_clean)
    raises("a product cannot reuse a variant's SKU", ValidationError,
           Product(
               name="Variant SKU", slug="variant-sku", sku="DS-H-CAN-001-STD", category=home,
               description="x", original_price=Decimal("10.00"), selling_price=Decimal("10.00"),
           ).full_clean)
    raises("SKU with spaces rejected", ValidationError,
           Product(
               name="Bad SKU", slug="bad-sku", sku="DS 001", category=home,
               description="x", original_price=Decimal("10.00"), selling_price=Decimal("10.00"),
           ).full_clean)
    raises("duplicate slug rejected", IntegrityError,
           lambda: Product.objects.create(
               name="Dup slug", slug="banarasi-silk-saree", sku="DS-X-005", category=home,
               description="x", original_price=Decimal("10.00"), selling_price=Decimal("10.00"),
           ))

    print("\n== variant and category consistency ==")
    raises("variant size must be offered by the product", ValidationError,
           ProductVariant(
               product=candle, size=medium, sku="DS-H-CAN-001-M", stock_quantity=1,
           ).full_clean)
    raises("variant colour must be offered by the product", ValidationError,
           ProductVariant(
               product=candle, color=maroon, sku="DS-H-CAN-001-MAR", stock_quantity=1,
           ).full_clean)
    offered = ProductVariant(
        product=saree, size=free, color=None, sku="DS-W-SAR-001-SZ", stock_quantity=1,
    )
    try:
        offered.full_clean()
        check("an offered size and colour passes validation", True)
    except ValidationError as exc:
        check("an offered size and colour passes validation", False, exc)
    raises("duplicate size/colour combination rejected by the database", IntegrityError,
           lambda: ProductVariant.objects.create(
               product=saree, size=free, color=maroon, sku="DS-W-SAR-001-MAR2", stock_quantity=1,
           ))
    raises("duplicate default variant rejected by the database", IntegrityError,
           lambda: ProductVariant.objects.create(
               product=candle, sku="DS-H-CAN-001-STD2", stock_quantity=1,
           ))
    raises("subcategory must belong to the product's category", ValidationError,
           Product(
               name="Mismatched", slug="mismatched", sku="DS-X-006", category=men,
               subcategory=sarees, description="x",
               original_price=Decimal("10.00"), selling_price=Decimal("10.00"),
           ).full_clean)

    print("\n== status flags ==")
    check("defaults: published, not new, not on sale",
          plain.is_published is True and plain.is_new_arrival is False and plain.is_on_sale is False)
    check("new-arrival and sale flags stored",
          saree.is_new_arrival is True and saree.is_on_sale is True)
    check("published filter finds all published products",
          Product.objects.filter(is_published=True).count() == 3)
    unpublished = Product.objects.create(
        name="Draft Kurta", slug="draft-kurta", sku="DS-W-KUR-001", category=women,
        description="Not ready yet.", original_price=Decimal("1200.00"),
        selling_price=Decimal("999.00"), is_published=False,
    )
    check("unpublished product hidden from the published filter",
          unpublished not in Product.objects.filter(is_published=True))

    print("\n== timestamps ==")
    before = saree.updated_at
    time.sleep(0.05)
    saree.name = "Banarasi Silk Saree (Festive)"
    saree.save()
    saree.refresh_from_db()
    check("updated_at moves on save", saree.updated_at > before)
    check("created_at stays put", saree.created_at < saree.updated_at)

    print("\n== relationships and deletion rules ==")
    check("a category with no products lists none", men.products.count() == 0)
    check("subcategory lists its products",
          set(sarees.products.values_list("slug", flat=True)) == {"banarasi-silk-saree"})
    check("size lists the products that offer it",
          list(free.products.values_list("slug", flat=True)) == ["banarasi-silk-saree"])
    raises("category with products is protected", ProtectedError, women.delete)
    raises("subcategory with products is protected", ProtectedError, sarees.delete)
    raises("size used by a variant is protected", ProtectedError, free.delete)
    raises("colour used by a variant is protected", ProtectedError, maroon.delete)

    image_count = ProductImage.objects.filter(product=saree).count()
    variant_count = ProductVariant.objects.filter(product=saree).count()
    saree.delete()
    check("deleting a product removes its images",
          ProductImage.objects.filter(id__in=[detail_image.pk, main_image.pk]).count() == 0
          and image_count == 2)
    check("deleting a product removes its variants",
          ProductVariant.objects.filter(id__in=[variant_maroon.pk, variant_ivory.pk]).count() == 0
          and variant_count == 2)
    check("sizes and colours survive product deletion",
          Size.objects.filter(pk=free.pk).exists() and Color.objects.filter(pk=maroon.pk).exists())
    check("categories survive product deletion",
          Category.objects.filter(pk=women.pk).exists())

    print("\n== rollback ==")
    transaction.set_rollback(True)

print(f"\nrows left after rollback: products={Product.objects.count()} "
      f"variants={ProductVariant.objects.count()} categories={Category.objects.count()}")
print("failures:", failures)
