"""Django admin configuration for the catalogue.

Products are edited on one page: gallery images and size/colour variants are
inlines, so a product, its pictures and its stock can be managed together.
Access is Django's own admin, restricted to staff accounts.
"""

from django.contrib import admin
from django.db.models import Count, Sum
from django.utils.html import format_html

from .forms import CatalogueProductForm
from .models import (
    Category,
    Color,
    Product,
    ProductImage,
    ProductVariant,
    Size,
    Subcategory,
)

admin.site.site_header = "Dream's Shopee administration"
admin.site.site_title = "Dream's Shopee admin"
admin.site.index_title = "Store management"


def image_thumbnail(image_field, alt):
    """Small preview used in inline and list views."""
    if not image_field:
        return "—"
    return format_html(
        '<img src="{}" alt="{}" style="height:64px;width:52px;object-fit:cover;'
        'border-radius:6px;border:1px solid #e5dcd4;">',
        image_field.url,
        alt,
    )


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ("preview", "image", "alt_text", "sort_order")
    readonly_fields = ("preview",)
    verbose_name = "product image"
    verbose_name_plural = "product images"

    @admin.display(description="Preview")
    def preview(self, obj):
        if obj is None or not obj.image:
            return "No image yet"
        return image_thumbnail(obj.image, obj.alt_text or obj.product.name)


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1
    fields = ("size", "color", "sku", "stock_quantity")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = CatalogueProductForm
    list_display = (
        "name",
        "sku",
        "category",
        "subcategory",
        "selling_price",
        "original_price",
        "stock_total",
        "is_published",
        "is_new_arrival",
        "is_on_sale",
        "updated_at",
    )
    list_display_links = ("name", "sku")
    list_editable = ("is_published", "is_new_arrival", "is_on_sale")
    list_filter = (
        "is_published",
        "is_new_arrival",
        "is_on_sale",
        "category",
        "subcategory",
        "sizes",
        "colors",
    )
    search_fields = ("name", "sku", "slug", "description", "fabric")
    list_select_related = ("category", "subcategory")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("sizes", "colors")
    readonly_fields = ("created_at", "updated_at")
    inlines = (ProductImageInline, ProductVariantInline)
    save_on_top = True
    fieldsets = (
        ("Product", {"fields": ("name", "slug", "sku", "category", "subcategory", "description")}),
        ("Pricing", {"fields": ("original_price", "selling_price")}),
        ("Fabric and care", {"fields": ("fabric", "care_instructions")}),
        ("Sizes and colours", {"fields": ("sizes", "colors")}),
        ("Visibility", {"fields": ("is_published", "is_new_arrival", "is_on_sale")}),
        ("Timestamps", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(stock_total_sum=Sum("variants__stock_quantity"))
        )

    @admin.display(description="Stock", ordering="stock_total_sum")
    def stock_total(self, obj):
        return obj.stock_total_sum or 0


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("thumbnail", "product", "alt_text", "sort_order", "created_at")
    list_select_related = ("product",)
    list_filter = ("product__category",)
    search_fields = ("product__name", "product__sku", "alt_text")

    @admin.display(description="Image")
    def thumbnail(self, obj):
        return image_thumbnail(obj.image, obj.alt_text or obj.product.name)


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("sku", "product", "size", "color", "stock_quantity", "updated_at")
    list_select_related = ("product", "size", "color")
    list_filter = ("size", "color", "product__category")
    search_fields = ("sku", "product__name", "product__sku")
    autocomplete_fields = ("product",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "subcategory_count", "product_count")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                subcategory_count_value=Count("subcategories", distinct=True),
                product_count_value=Count("products", distinct=True),
            )
        )

    @admin.display(description="Subcategories", ordering="subcategory_count_value")
    def subcategory_count(self, obj):
        return obj.subcategory_count_value

    @admin.display(description="Products", ordering="product_count_value")
    def product_count(self, obj):
        return obj.product_count_value


@admin.register(Subcategory)
class SubcategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "slug", "product_count")
    list_select_related = ("category",)
    list_filter = ("category",)
    search_fields = ("name", "slug", "category__name")
    prepopulated_fields = {"slug": ("name",)}

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(product_count_value=Count("products"))

    @admin.display(description="Products", ordering="product_count_value")
    def product_count(self, obj):
        return obj.product_count_value


@admin.register(Size)
class SizeAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "product_count")
    list_editable = ("sort_order",)
    search_fields = ("name",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(product_count_value=Count("products"))

    @admin.display(description="Products", ordering="product_count_value")
    def product_count(self, obj):
        return obj.product_count_value


@admin.register(Color)
class ColorAdmin(admin.ModelAdmin):
    list_display = ("name", "swatch", "hex_code", "product_count")
    search_fields = ("name", "hex_code")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(product_count_value=Count("products"))

    @admin.display(description="Swatch")
    def swatch(self, obj):
        if not obj.hex_code:
            return "—"
        return format_html(
            '<span style="display:inline-block;height:18px;width:36px;border-radius:4px;'
            'border:1px solid #e5dcd4;background:{};"></span>',
            obj.hex_code,
        )

    @admin.display(description="Products", ordering="product_count_value")
    def product_count(self, obj):
        return obj.product_count_value
