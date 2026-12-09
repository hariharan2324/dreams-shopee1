"""Database models for the store.

The custom user model backs accounts. The catalogue models describe categories,
products, images and per-size/colour variants. Carts and wishlists store what a
customer has picked; they belong to an account or, for guests, to an opaque
token kept in the Django session (see ``store/shopping.py``).
"""

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q


class UserManager(BaseUserManager):
    """Create users with an email address instead of a username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.password = make_password(password)
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, username):
        """Look the account up case-insensitively, since emails are lower-cased."""
        return self.get(**{f"{self.model.USERNAME_FIELD}__iexact": username})

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("A superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_superuser=True.")

        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Store account identified by a unique email address.

    Inherits first name, last name, active flag, staff flag, superuser flag and
    the group / permission tables from ``AbstractUser``. Passwords are hashed by
    Django's configured password hashers.
    """

    username = None
    email = models.EmailField("email address", unique=True)
    phone_number = models.CharField(max_length=15, blank=True)
    email_verified = models.BooleanField(default=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["-date_joined"]

    def __str__(self):
        return self.email


SKU_VALIDATOR = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9_-]*$",
    "Use letters, numbers, hyphens or underscores, starting with a letter or number.",
)


def product_image_path(instance, filename):
    """Store uploads under a folder named after the product, with a unique name."""
    suffix = Path(filename).suffix.lower()
    try:
        folder = instance.product.slug or "unassigned"
    except Product.DoesNotExist:  # product not saved yet
        folder = "unassigned"
    return f"products/{folder}/{uuid4().hex}{suffix}"


def category_image_path(instance, filename):
    return f"categories/{instance.slug}/{uuid4().hex}{Path(filename).suffix.lower()}"


class Category(models.Model):
    """Top-level shop category, e.g. Men, Women, Kids."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to=category_image_path, blank=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Subcategory(models.Model):
    """A collection inside a category, e.g. Sarees under Women."""

    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="subcategories"
    )
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["category__name", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "slug"], name="unique_subcategory_slug_per_category"
            ),
        ]

    def __str__(self):
        return f"{self.name} · {self.category.name}"


class Size(models.Model):
    """A size offered by clothing, e.g. S, M, L or Free Size."""

    name = models.CharField(max_length=32, unique=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class Color(models.Model):
    """A colour offered by a product, with an optional swatch hex code."""

    name = models.CharField(max_length=40, unique=True)
    hex_code = models.CharField(
        max_length=7,
        blank=True,
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Use a hex colour such as #66224d.")],
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    """A published or draft catalogue item.

    Sizes and colours are optional: clothing declares them through the
    many-to-many fields, while non-clothing items can leave both empty and use a
    single default variant (or none at all).
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    sku = models.CharField(max_length=64, unique=True, validators=[SKU_VALIDATOR])
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products"
    )
    subcategory = models.ForeignKey(
        Subcategory,
        on_delete=models.PROTECT,
        related_name="products",
        null=True,
        blank=True,
    )
    description = models.TextField()
    fabric = models.CharField(max_length=200, blank=True)
    care_instructions = models.TextField(blank=True)
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    selling_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    sizes = models.ManyToManyField(Size, related_name="products", blank=True)
    colors = models.ManyToManyField(Color, related_name="products", blank=True)
    is_new_arrival = models.BooleanField(default=False)
    is_on_sale = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    archived_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(archived_at__isnull=True) | Q(is_published=False),
                name="archived_product_is_unpublished",
            ),
            models.CheckConstraint(
                condition=Q(selling_price__gte=Decimal("0.01")),
                name="product_selling_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(original_price__gte=F("selling_price")),
                name="product_original_price_covers_selling",
            ),
        ]
        indexes = [
            models.Index(fields=["is_published", "is_new_arrival"], name="product_pub_new_idx"),
            models.Index(fields=["category", "is_published"], name="product_cat_pub_idx"),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        errors = {}
        if (
            self.original_price is not None
            and self.selling_price is not None
            and self.selling_price > self.original_price
        ):
            errors["selling_price"] = (
                "The selling price cannot be higher than the original price."
            )
        if self.category_id and self.subcategory_id:
            if self.subcategory.category_id != self.category_id:
                errors["subcategory"] = (
                    "The subcategory must belong to the selected category."
                )
        if self.sku and ProductVariant.objects.filter(sku__iexact=self.sku).exists():
            errors["sku"] = "This SKU is already used by a product variant."
        if errors:
            raise ValidationError(errors)


class ProductImage(models.Model):
    """A gallery image for a product; the first by sort order is the primary one."""

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to=product_image_path)
    alt_text = models.CharField(max_length=200, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.alt_text or f"Image for {self.product.name}"


class ProductVariant(models.Model):
    """A buyable size/colour combination with its own SKU and online stock."""

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="variants"
    )
    size = models.ForeignKey(
        Size, on_delete=models.PROTECT, related_name="variants", null=True, blank=True
    )
    color = models.ForeignKey(
        Color, on_delete=models.PROTECT, related_name="variants", null=True, blank=True
    )
    sku = models.CharField(max_length=64, unique=True, validators=[SKU_VALIDATOR])
    stock_quantity = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product__name", "size__sort_order", "color__name"]
        constraints = [
            # NULLS NOT DISTINCT, so a product cannot have two "no size, no colour"
            # variants either.
            models.UniqueConstraint(
                fields=["product", "size", "color"],
                nulls_distinct=False,
                name="unique_variant_per_size_and_color",
            ),
            models.CheckConstraint(
                condition=Q(stock_quantity__gte=0),
                name="variant_stock_non_negative",
            ),
        ]

    def __str__(self):
        options = " / ".join(
            str(part) for part in (self.size, self.color) if part is not None
        )
        return f"{self.product.name} ({options or 'default'})"

    def _offered(self, field):
        """Ids the product offers for ``size``/``colors``.

        The admin product form saves sizes and colours after the inline variants
        are validated, so it leaves the pending selection on the product instance;
        use that when present and fall back to the stored relations.
        """
        product = self._state.fields_cache.get("product")
        if product is None and self.product_id:
            product = self.product
        if product is None:
            return set()
        pending = getattr(product, f"_offered_{field}_ids", None)
        if pending is not None:
            return pending
        if not product.pk:
            return set()
        relation = "sizes" if field == "size" else "colors"
        return set(getattr(product, relation).values_list("pk", flat=True))

    def clean(self):
        errors = {}
        if self.size_id and self.size_id not in self._offered("size"):
            errors["size"] = "This product does not offer the selected size."
        if self.color_id and self.color_id not in self._offered("color"):
            errors["color"] = "This product does not offer the selected colour."
        if self.sku:
            if Product.objects.filter(sku__iexact=self.sku).exists():
                errors["sku"] = "This SKU is already used by a product."
            elif (
                ProductVariant.objects.filter(sku__iexact=self.sku)
                .exclude(pk=self.pk)
                .exists()
            ):
                errors["sku"] = "Another variant already uses this SKU."
        if errors:
            raise ValidationError(errors)


class Cart(models.Model):
    """A shopping bag owned by an account or by one guest session.

    Exactly one owner is set: ``user`` for signed-in customers, otherwise
    ``guest_token``, an opaque value held in the guest's session. Prices are not
    copied here — every total is read from the product when the cart is shown.
    """

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="cart", null=True, blank=True
    )
    guest_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(user__isnull=False, guest_token__isnull=True)
                    | Q(user__isnull=True, guest_token__isnull=False)
                ),
                name="cart_has_exactly_one_owner",
            ),
        ]

    def __str__(self):
        owner = self.user or f"guest {self.guest_token or ''}".strip()
        return f"Cart for {owner}"


class CartItem(models.Model):
    """One product in a cart, with the size and colour the customer picked.

    Stock is checked against the matching variant when the line is written but
    is never reserved or deducted here.
    """

    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="cart_items"
    )
    size = models.ForeignKey(
        Size, on_delete=models.PROTECT, related_name="cart_items", null=True, blank=True
    )
    color = models.ForeignKey(
        Color, on_delete=models.PROTECT, related_name="cart_items", null=True, blank=True
    )
    quantity = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product", "size", "color"],
                nulls_distinct=False,
                name="unique_cart_line_per_options",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="cart_item_quantity_positive",
            ),
        ]

    def __str__(self):
        options = " / ".join(
            str(part) for part in (self.size, self.color) if part is not None
        )
        return f"{self.quantity} × {self.product.name} ({options or 'default'})"


class Wishlist(models.Model):
    """Saved products for an account or one guest session."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="wishlist", null=True, blank=True
    )
    guest_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(user__isnull=False, guest_token__isnull=True)
                    | Q(user__isnull=True, guest_token__isnull=False)
                ),
                name="wishlist_has_exactly_one_owner",
            ),
        ]

    def __str__(self):
        owner = self.user or f"guest {self.guest_token or ''}".strip()
        return f"Wishlist for {owner}"


PINCODE_VALIDATOR = RegexValidator(
    r"^[1-9][0-9]{5}$",
    "Enter a six-digit PIN code, for example 600096.",
)

PHONE_VALIDATOR = RegexValidator(
    r"^\+?[0-9]{10,15}$",
    "Enter a phone number with 10 to 15 digits, for example 9876543210.",
)


class Address(models.Model):
    """A delivery address saved by one customer.

    One address per account may be the default; it is pre-selected at checkout.
    Guests never reach this table — their checkout address stays in the session.
    """

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="addresses"
    )
    label = models.CharField(
        max_length=40, blank=True, help_text="For example Home, Work or Parents."
    )
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=16, validators=[PHONE_VALIDATOR])
    line1 = models.CharField("address line 1", max_length=200)
    line2 = models.CharField("address line 2", max_length=200, blank=True)
    locality = models.CharField(max_length=120, blank=True)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=120)
    pincode = models.CharField("PIN code", max_length=6, validators=[PINCODE_VALIDATOR])
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-updated_at", "-id"]
        verbose_name_plural = "addresses"
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_default=True),
                name="one_default_address_per_user",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "is_default"], name="address_user_default_idx"),
        ]

    def __str__(self):
        return f"{self.full_name}, {self.city} {self.pincode}"

    def save(self, *args, **kwargs):
        # Clear the previous default first: the partial unique index allows only
        # one per account.
        if self.is_default and self.user_id:
            Address.objects.filter(user_id=self.user_id, is_default=True).exclude(
                pk=self.pk
            ).update(is_default=False)
        super().save(*args, **kwargs)

    @property
    def summary_lines(self):
        """The address as it reads on an envelope."""
        lines = [self.line1]
        if self.line2:
            lines.append(self.line2)
        tail = ", ".join(
            part for part in (self.locality, self.city) if part
        )
        lines.append(f"{tail}, {self.state} {self.pincode}".strip(", "))
        return lines


class WishlistItem(models.Model):
    """A product a customer saved for later."""

    wishlist = models.ForeignKey(
        Wishlist, on_delete=models.CASCADE, related_name="items"
    )
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="wishlist_items"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["wishlist", "product"], name="unique_wishlist_product"
            ),
        ]

    def __str__(self):
        return f"{self.product.name} saved"


def generate_order_number():
    return f"DS-{uuid4().hex.upper()}"


class OrderStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    CONFIRMED = "confirmed", "Confirmed"
    SHIPPED = "shipped", "Shipped"
    DELIVERED = "delivered", "Delivered"
    CANCELLED = "cancelled", "Cancelled"


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class Order(models.Model):
    """Contact, delivery and pricing snapshots for an account or guest."""

    order_number = models.CharField(max_length=40, unique=True, default=generate_order_number)
    checkout_token = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    guest_access_token = models.UUIDField(null=True, blank=True, db_index=True, editable=False)
    customer = models.ForeignKey(
        User, on_delete=models.SET_NULL, related_name="orders", null=True, blank=True
    )
    customer_name = models.CharField(max_length=150)
    customer_email = models.EmailField()
    customer_phone = models.CharField(max_length=16, validators=[PHONE_VALIDATOR])

    delivery_name = models.CharField(max_length=150)
    delivery_phone = models.CharField(max_length=16, validators=[PHONE_VALIDATOR])
    delivery_line1 = models.CharField("delivery address line 1", max_length=200)
    delivery_line2 = models.CharField("delivery address line 2", max_length=200, blank=True)
    delivery_locality = models.CharField(max_length=120, blank=True)
    delivery_city = models.CharField(max_length=120)
    delivery_state = models.CharField(max_length=120)
    delivery_pincode = models.CharField("delivery PIN code", max_length=6, validators=[PINCODE_VALIDATOR])

    subtotal = models.DecimalField(
        max_digits=20, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))]
    )
    discount = models.DecimalField(
        max_digits=20, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    shipping_charges = models.DecimalField(
        max_digits=20, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    total_amount = models.GeneratedField(
        expression=F("subtotal") - F("discount") + F("shipping_charges"),
        output_field=models.DecimalField(max_digits=21, decimal_places=2),
        db_persist=True,
    )
    order_status = models.CharField(max_length=12, choices=OrderStatus.choices, default=OrderStatus.PENDING)
    payment_status = models.CharField(max_length=12, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(subtotal__gte=0, discount__gte=0, shipping_charges__gte=0),
                name="order_amounts_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(discount__lte=F("subtotal")),
                name="order_discount_within_subtotal",
            ),
            models.CheckConstraint(
                condition=Q(order_status__in=OrderStatus.values),
                name="order_valid_order_status",
            ),
            models.CheckConstraint(
                condition=Q(payment_status__in=PaymentStatus.values),
                name="order_valid_payment_status",
            ),
        ]

    def __str__(self):
        return self.order_number


class OrderItem(models.Model):
    """A line's purchased details, independent of the live catalogue."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="order_items", null=True, blank=True
    )
    variant = models.ForeignKey(
        ProductVariant, on_delete=models.PROTECT, related_name="order_items", null=True, blank=True
    )
    product_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=64, validators=[SKU_VALIDATOR])
    size = models.CharField(max_length=32, blank=True)
    color = models.CharField("colour", max_length=40, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))]
    )
    line_total = models.GeneratedField(
        expression=F("unit_price") * F("quantity"),
        output_field=models.DecimalField(max_digits=20, decimal_places=2),
        db_persist=True,
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1), name="order_item_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="order_item_price_non_negative"),
        ]

    def clean(self):
        if self.variant_id and not ProductVariant.objects.filter(
            pk=self.variant_id, product_id=self.product_id
        ).exists():
            raise ValidationError({"variant": "The variant must belong to the selected product."})

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"


class DashboardLoginWindow(models.Model):
    """A shared rate limit for one hashed admin login identifier."""

    key = models.CharField(max_length=64, primary_key=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)
