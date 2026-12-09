from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from .catalogue_edits import IMAGE_ACCEPT, validate_image_upload
from .forms import CatalogueProductForm
from .models import Category, Color, Product, ProductImage, ProductVariant, Size, Subcategory


class SubcategorySelect(forms.Select):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if value:
            option["attrs"]["data-category"] = value.instance.category_id
        return option


class DashboardProductForm(CatalogueProductForm):
    revision = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta(CatalogueProductForm.Meta):
        fields = (
            "name", "sku", "category", "subcategory", "description", "fabric",
            "care_instructions", "original_price", "selling_price", "sizes", "colors",
            "is_published", "is_new_arrival", "is_on_sale",
        )
        labels = {
            "original_price": "Original price (₹)", "selling_price": "Selling price (₹)",
            "colors": "Colours", "is_published": "Publish to storefront",
            "is_new_arrival": "Show in New Arrivals", "is_on_sale": "Show in Sale",
        }
        widgets = {
            "subcategory": SubcategorySelect,
            "sizes": forms.CheckboxSelectMultiple,
            "colors": forms.CheckboxSelectMultiple,
            "description": forms.Textarea(attrs={"rows": 4}),
            "care_instructions": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["revision"] = self.instance.updated_at.isoformat()
            self.fields["is_published"].disabled = self.instance.archived_at is not None
        else:
            self.initial["is_published"] = False

    def clean_sku(self):
        sku = self.cleaned_data["sku"]
        if Product.objects.filter(sku__iexact=sku).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Another product already uses this SKU.")
        return sku

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk and cleaned.get("revision") != self.initial["revision"]:
            raise ValidationError("This product changed after you opened it. Reload it before editing again.")
        return cleaned


class ProductFilters(forms.Form):
    q = forms.CharField(required=False, max_length=200, label="Search products")
    category = forms.ModelChoiceField(required=False, queryset=Category.objects.all())
    status = forms.ChoiceField(required=False, choices=(
        ("", "Active products"), ("published", "Published"), ("draft", "Draft"),
        ("archived", "Archived"), ("all", "All products"),
    ))
    collection = forms.ChoiceField(required=False, choices=(
        ("", "All collections"), ("new", "New Arrivals"), ("sale", "Sale"),
    ))


class DashboardImageForm(forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = ("image", "alt_text", "sort_order")
        labels = {"image": "Photo", "alt_text": "Image description", "sort_order": "Position"}
        widgets = {
            "image": forms.FileInput(attrs={"accept": IMAGE_ACCEPT, "data-photo-input": ""}),
            "sort_order": forms.NumberInput(attrs={"data-image-position": ""}),
        }

    def clean_image(self):
        return validate_image_upload(self.cleaned_data["image"])


class DashboardVariantForm(forms.ModelForm):
    revision = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = ProductVariant
        fields = ("size", "color", "sku", "stock_quantity")
        labels = {"color": "Colour", "stock_quantity": "Online stock"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["revision"] = self.instance.updated_at.isoformat()

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk and cleaned.get("revision") != self.initial["revision"]:
            raise ValidationError("Online stock or variant details changed. Reload the product before editing again.")
        return cleaned


class DashboardInlineFormSet(BaseInlineFormSet):
    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        expected = {row.pk for row in self.get_queryset()}
        submitted = [form.instance.pk for form in self.initial_forms]
        if set(submitted) != expected or len(submitted) != len(expected):
            raise ValidationError("The product rows changed. Reload the product and try again.")
        for form in self.forms:
            if not form.has_changed() or not hasattr(form, "cleaned_data"):
                continue
            if form.cleaned_data.get("DELETE"):
                if not form.instance.pk:
                    continue
                operation = "delete"
            else:
                operation = "change" if form.instance.pk else "add"
            if not self.user.has_perm(f"store.{operation}_{self.model._meta.model_name}"):
                raise ValidationError(f"You do not have permission to {operation} these rows.")


class DashboardVariantFormSet(DashboardInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        ordered_variants = set(
            ProductVariant.objects.filter(pk__in=[row.pk for row in self.get_queryset()], order_items__isnull=False)
            .values_list("pk", flat=True)
        )
        skus = {self.instance.sku.casefold()}
        combinations = set()
        for form in self.forms:
            data = form.cleaned_data
            if not data:
                continue
            if form.instance.pk in ordered_variants:
                if data.get("DELETE"):
                    raise ValidationError("A variant with order history cannot be removed. Set its online stock to zero instead.")
                if {"size", "color"}.intersection(form.changed_data):
                    raise ValidationError("A variant with order history must keep its size and colour. Add a new variant instead.")
            if data.get("DELETE"):
                continue
            sku = data["sku"].casefold()
            combination = (data.get("size"), data.get("color"))
            if sku in skus:
                raise ValidationError("Give each variant a unique SKU that differs from the product SKU.")
            if combination in combinations:
                raise ValidationError("Enter only one variant per size and colour, including the default variant.")
            skus.add(sku)
            combinations.add(combination)


ImageForms = inlineformset_factory(
    Product, ProductImage, form=DashboardImageForm, formset=DashboardInlineFormSet, extra=1,
)
VariantForms = inlineformset_factory(
    Product, ProductVariant, form=DashboardVariantForm, formset=DashboardVariantFormSet, extra=1,
)


class SizeChoiceForm(forms.ModelForm):
    class Meta:
        model = Size
        fields = ("name",)


class ColourChoiceForm(forms.ModelForm):
    class Meta:
        model = Color
        fields = ("name", "hex_code")
