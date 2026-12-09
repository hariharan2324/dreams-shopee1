"""Authentication and delivery-address forms.

Plain Django forms with server-side validation. Widget classes mirror the
existing markup so the storefront design stays unchanged.
"""

import re

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import Address, Product

User = get_user_model()


class CatalogueProductForm(forms.ModelForm):
    """Expose submitted options to variant validation before saving the product."""

    class Meta:
        model = Product
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        sizes = cleaned.get("sizes")
        colors = cleaned.get("colors")
        if sizes is not None:
            self.instance._offered_size_ids = {size.pk for size in sizes}
        if colors is not None:
            self.instance._offered_color_ids = {color.pk for color in colors}
        return cleaned

INPUT_CLASS = (
    "mt-1.5 w-full rounded-lg border border-input bg-background px-3.5 py-3 "
    "text-sm focus:border-primary focus:outline-none"
)
PASSWORD_CLASS = (
    "w-full rounded-lg border border-input bg-background px-3.5 py-3 pr-11 "
    "text-sm focus:border-primary focus:outline-none"
)


class RegisterForm(forms.ModelForm):
    """Customer sign-up: name, email, phone and password."""

    first_name = forms.CharField(
        label="First name",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "given-name", "class": INPUT_CLASS}),
    )
    last_name = forms.CharField(
        label="Last name",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "family-name", "class": INPUT_CLASS}),
    )
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "class": INPUT_CLASS,
            }
        ),
    )
    phone_number = forms.CharField(
        label="Phone number",
        max_length=15,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "tel",
                "placeholder": "10-digit mobile number",
                "class": INPUT_CLASS,
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "At least 8 characters",
                "class": PASSWORD_CLASS,
            },
            render_value=False,
        ),
    )
    accept_terms = forms.BooleanField(
        required=True,
        error_messages={"required": "Please accept the terms and privacy policy to continue."},
        widget=forms.CheckboxInput(
            attrs={"class": "mt-0.5 h-4 w-4 rounded border-input text-primary focus:ring-primary"}
        ),
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone_number"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"].strip()
        digits = phone.replace(" ", "").replace("-", "")
        if digits.startswith("+"):
            digits = digits[1:]
        if not digits.isdigit() or not 10 <= len(digits) <= 15:
            raise ValidationError("Enter a valid phone number, for example 9876543210.")
        return phone

    def clean_password(self):
        password = self.cleaned_data["password"]
        candidate = User(
            first_name=self.data.get("first_name", ""),
            last_name=self.data.get("last_name", ""),
            email=self.data.get("email", ""),
        )
        validate_password(password, user=candidate)
        return password

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user


# Fields a delivery address collects, in the order the forms show them.
ADDRESS_FIELDS = [
    "label",
    "full_name",
    "phone_number",
    "line1",
    "line2",
    "locality",
    "city",
    "state",
    "pincode",
]

ADDRESS_INPUT_CLASS = (
    "mt-1.5 w-full rounded-lg border border-input bg-background px-3.5 py-2.5 "
    "text-sm focus:border-primary focus:outline-none"
)


def normalise_phone(value):
    """Drop the spacing customers type and keep an optional leading +."""
    return (value or "").strip().replace(" ", "").replace("-", "")


class AddressForm(forms.ModelForm):
    """A saved delivery address, or the temporary one used at checkout."""

    phone_number = forms.CharField(
        max_length=32,
        widget=forms.TextInput(attrs={
            "class": ADDRESS_INPUT_CLASS,
            "autocomplete": "tel",
            "inputmode": "tel",
        }),
    )

    class Meta:
        model = Address
        fields = ADDRESS_FIELDS
        widgets = {
            "label": forms.TextInput(
                attrs={"class": ADDRESS_INPUT_CLASS, "placeholder": "Home, Work, Parents…"}
            ),
            "full_name": forms.TextInput(
                attrs={"class": ADDRESS_INPUT_CLASS, "autocomplete": "name"}
            ),
            "line1": forms.TextInput(
                attrs={
                    "class": ADDRESS_INPUT_CLASS,
                    "autocomplete": "address-line1",
                    "placeholder": "Flat, house no., building, street",
                }
            ),
            "line2": forms.TextInput(
                attrs={
                    "class": ADDRESS_INPUT_CLASS,
                    "autocomplete": "address-line2",
                    "placeholder": "Area, landmark (optional)",
                }
            ),
            "locality": forms.TextInput(
                attrs={
                    "class": ADDRESS_INPUT_CLASS,
                    "autocomplete": "address-level3",
                    "placeholder": "Locality or area (optional)",
                }
            ),
            "city": forms.TextInput(
                attrs={"class": ADDRESS_INPUT_CLASS, "autocomplete": "address-level2"}
            ),
            "state": forms.TextInput(
                attrs={"class": ADDRESS_INPUT_CLASS, "autocomplete": "address-level1"}
            ),
            "pincode": forms.TextInput(
                attrs={
                    "class": ADDRESS_INPUT_CLASS,
                    "autocomplete": "postal-code",
                    "inputmode": "numeric",
                    "maxlength": "6",
                    "placeholder": "6-digit PIN code",
                }
            ),
        }

    def clean_label(self):
        return " ".join((self.cleaned_data.get("label") or "").split())

    def clean_full_name(self):
        name = " ".join((self.cleaned_data.get("full_name") or "").split())
        if len(name) < 2:
            raise ValidationError("Enter the full name for this address.")
        return name

    def clean_phone_number(self):
        phone = normalise_phone(self.cleaned_data.get("phone_number"))
        if not re.fullmatch(r"\+?[0-9]{10,15}", phone):
            raise ValidationError("Enter a valid phone number, for example 9876543210.")
        return phone

    def clean_line1(self):
        line = " ".join((self.cleaned_data.get("line1") or "").split())
        if len(line) < 4:
            raise ValidationError("Enter the house or building and street.")
        return line

    def clean_city(self):
        city = " ".join((self.cleaned_data.get("city") or "").split())
        if len(city) < 2:
            raise ValidationError("Enter the city or town.")
        return city

    def clean_state(self):
        state = " ".join((self.cleaned_data.get("state") or "").split())
        if len(state) < 2:
            raise ValidationError("Enter the state.")
        return state

    def clean_pincode(self):
        pincode = (self.cleaned_data.get("pincode") or "").strip()
        if not re.fullmatch(r"[1-9][0-9]{5}", pincode):
            raise ValidationError(
                "Enter a valid six-digit PIN code, for example 600096."
            )
        return pincode


class CheckoutContactForm(forms.Form):
    email = forms.EmailField(max_length=254)
    phone = forms.CharField(max_length=32)

    def clean_phone(self):
        phone = normalise_phone(self.cleaned_data["phone"])
        if not re.fullmatch(r"\+?[0-9]{10,15}", phone):
            raise ValidationError("Enter a valid phone number, for example 9876543210.")
        return phone


class LoginForm(forms.Form):
    """Sign in with email and password."""

    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "class": INPUT_CLASS,
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "Enter your password",
                "class": PASSWORD_CLASS,
            }
        ),
    )
    remember = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(
            attrs={"class": "h-4 w-4 rounded border-input text-primary focus:ring-primary"}
        ),
    )

    error_messages = {
        "invalid_login": "Email or password is incorrect.",
        "inactive": "This account is inactive.",
    }

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        cleaned_data = super().clean()
        email = cleaned_data.get("email")
        password = cleaned_data.get("password")
        if not email or not password:
            return cleaned_data

        # Staff passwords are checked only on the rate-limited dashboard route.
        if User.objects.filter(email=email, is_staff=True).exists():
            User().set_password(password)
            raise ValidationError(self.error_messages["invalid_login"], code="invalid_login")
        self.user = authenticate(self.request, email=email, password=password)
        if self.user is None:
            raise ValidationError(self.error_messages["invalid_login"], code="invalid_login")
        if not self.user.is_active:
            raise ValidationError(self.error_messages["inactive"], code="inactive")
        return cleaned_data

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)

    def get_user(self):
        return getattr(self, "user", None)


class PasswordResetRequestForm(PasswordResetForm):
    """Ask for the email address on the account."""

    email = forms.EmailField(
        label="Email address",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "class": INPUT_CLASS,
            }
        ),
    )


class SetNewPasswordForm(SetPasswordForm):
    """Choose a new password; Django's form checks the match and validators."""

    new_password1 = forms.CharField(
        label="New password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "At least 8 characters",
                "class": PASSWORD_CLASS,
            },
            render_value=False,
        ),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "Repeat your new password",
                "class": PASSWORD_CLASS,
            },
            render_value=False,
        ),
    )
