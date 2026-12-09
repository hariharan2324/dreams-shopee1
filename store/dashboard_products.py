"""Catalogue editing through the existing staff dashboard."""

import logging
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_http_methods, require_safe

from .catalogue_edits import lock_catalogue, remove_unused_images
from .dashboard_auth import dashboard_required
from .dashboard_product_forms import (
    ColourChoiceForm, DashboardProductForm, ImageForms, ProductFilters, SizeChoiceForm, VariantForms,
)
from .dashboard_views import dashboard_context
from .models import Product, ProductImage, ProductVariant


logger = logging.getLogger(__name__)


@never_cache
@require_safe
@dashboard_required
@permission_required("store.view_product", raise_exception=True)
def product_list(request):
    filters = ProductFilters(request.GET)
    filters.is_valid()
    values = filters.cleaned_data
    products = Product.objects.select_related("category", "subcategory").annotate(
        online_stock=Sum("variants__stock_quantity")
    )
    search = values.get("q")
    if search:
        variant_match = ProductVariant.objects.filter(product_id=OuterRef("pk"), sku__icontains=search)
        products = products.filter(
            Q(name__icontains=search) | Q(sku__icontains=search) | Q(Exists(variant_match))
        )
    if values.get("category"):
        products = products.filter(category=values["category"])
    status = values.get("status")
    if status == "archived":
        products = products.filter(archived_at__isnull=False)
    elif status != "all":
        products = products.filter(archived_at__isnull=True)
        if status in {"draft", "published"}:
            products = products.filter(is_published=status == "published")
    if values.get("collection") == "new":
        products = products.filter(is_new_arrival=True)
    elif values.get("collection") == "sale":
        products = products.filter(is_on_sale=True)

    page = Paginator(products.order_by("-updated_at", "-pk"), 20).get_page(request.GET.get("page"))
    return render(request, "dashboard/products/list.html", {
        **dashboard_context("products"), "filters": filters, "product_page": page,
    })


def _editor_forms(request, product, *, lock=False):
    data = request.POST if request.method == "POST" else None
    images = product.images.order_by("sort_order", "pk") if product.pk else ProductImage.objects.none()
    variants = ProductVariant.objects.filter(product_id=product.pk).order_by("pk")
    if lock:
        variants = variants.select_for_update(no_key=True)
    return (
        DashboardProductForm(data, instance=product),
        ImageForms(data, request.FILES or None, instance=product, queryset=images, user=request.user, prefix="images"),
        VariantForms(data, instance=product, queryset=variants, user=request.user, prefix="variants"),
    )


def _save_images(formset, old_names, new_names):
    changed = formset.save(commit=False)
    obsolete = {old_names[image.pk] for image in formset.deleted_objects}
    for image in formset.deleted_objects:
        image.delete()
    for image in changed:
        previous = old_names.get(image.pk)
        upload = not image.image._committed
        try:
            image.save()
        finally:
            if upload and image.image._committed:
                new_names.add(image.image.name)
        if upload and previous:
            obsolete.add(previous)
    transaction.on_commit(lambda: remove_unused_images(ProductImage, obsolete), robust=True)


def _save_editor(form, images, variants, old_names, new_names):
    product = form.save(commit=False)
    if not product.slug:
        base = slugify(product.name)[:200] or "product"
        product.slug = base
        if Product.objects.filter(slug=base).exists():
            product.slug = f"{base}-{uuid4().hex[:12]}"
    product.save()
    form.save_m2m()
    variants.save()
    _save_images(images, old_names, new_names)


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
@dashboard_required
def product_editor(request, pk=None):
    permission = "store.add_product" if pk is None else "store.change_product"
    if not request.user.has_perm(permission):
        raise PermissionDenied

    error = ""
    if request.method == "POST":
        new_names = set()
        try:
            saved = False
            with transaction.atomic():
                lock_catalogue()
                product = get_object_or_404(Product.objects.select_for_update(no_key=True), pk=pk) if pk else Product()
                old_names = dict(product.images.values_list("pk", "image")) if pk else {}
                form, images, variants = _editor_forms(request, product, lock=True)
                if all([form.is_valid(), images.is_valid(), variants.is_valid()]):
                    _save_editor(form, images, variants, old_names, new_names)
                    saved = True
            if saved:
                messages.success(request, "Product saved." if pk else "Product added.")
                if request.user.has_perm("store.change_product"):
                    return redirect("dashboard:product_edit", pk=product.pk)
                return redirect("dashboard:products" if request.user.has_perm("store.view_product") else "dashboard:home")
        except (IntegrityError, OSError) as exc:
            # PostgreSQL has already rolled back; storage writes need separate cleanup.
            remove_unused_images(ProductImage, new_names)
            logger.warning("Product save did not complete", exc_info=True)
            error = (
                "A product or variant changed while saving. Reload the product and try again."
                if isinstance(exc, IntegrityError) else "An image could not be saved. Try uploading it again."
            )
        except Exception:
            if new_names:
                remove_unused_images(ProductImage, new_names)
            raise
    else:
        product = get_object_or_404(Product, pk=pk) if pk else Product()
        form, images, variants = _editor_forms(request, product)

    return render(request, "dashboard/products/editor.html", {
        **dashboard_context("products"), "product": product, "editing": pk is not None,
        "form": form, "images": images, "variants": variants, "save_error": error,
    }, status=400 if request.method == "POST" else 200)


@never_cache
@require_POST
@dashboard_required
@permission_required("store.change_product", raise_exception=True)
@transaction.atomic
def product_archive(request, pk, *, restore=False):
    product = get_object_or_404(Product.objects.select_for_update(no_key=True), pk=pk)
    if restore and product.archived_at:
        product.archived_at = None
        messages.success(request, "Product restored to drafts.")
    elif not restore and product.archived_at is None:
        product.archived_at = timezone.now()
        product.is_published = False
        messages.success(request, "Product archived and removed from the storefront.")
    else:
        return redirect("dashboard:product_edit", pk=pk)
    product.save(update_fields=["archived_at", "is_published", "updated_at"])
    return redirect("dashboard:product_edit", pk=pk)


@never_cache
@require_POST
@dashboard_required
@transaction.atomic
def product_option(request, *, kind):
    form_class = SizeChoiceForm if kind == "size" else ColourChoiceForm
    model = form_class._meta.model
    if not (
        request.user.has_perm(f"store.add_{model._meta.model_name}")
        and (request.user.has_perm("store.add_product") or request.user.has_perm("store.change_product"))
    ):
        raise PermissionDenied
    lock_catalogue()
    form = form_class(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": {key: list(errors) for key, errors in form.errors.items()}}, status=400)
    option = model.objects.filter(name__iexact=form.cleaned_data["name"]).first()
    if option is None:
        option = form.save()
    return JsonResponse({"id": option.pk, "label": option.name})
