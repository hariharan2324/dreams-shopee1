"""Read-only dashboard pages and the dedicated staff sign-in flow."""

from django import forms
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe, require_http_methods

from .dashboard_auth import (
    DASHBOARD_SESSION_KEY, dashboard_authorized, dashboard_required, login_retry_after, staff_allowed,
)


MODULES = (
    ("products", "Products", "Product listings and online stock"),
    ("categories", "Categories", "Catalogue organisation"),
    ("orders", "Orders", "Order history and fulfilment"),
    ("customers", "Customers", "Customer accounts"),
)


class DashboardLoginForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email address",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "username", "autocapitalize": "none"}),
    )
    password = forms.CharField(
        label="Password", strip=False, max_length=4096,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    error_messages = {
        "invalid_login": "The email address or password is incorrect.",
        "inactive": "The email address or password is incorrect.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].lower()

    def confirm_login_allowed(self, user):
        if not staff_allowed(user):
            raise self.get_invalid_login_error()


def _dashboard_path(candidate):
    # An exact allowlist keeps login redirects inside the dashboard.
    routes = ("home", *(name for name, _, _ in MODULES))
    return candidate if candidate in {reverse(f"dashboard:{name}") for name in routes} else None


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def sign_in(request):
    target = _dashboard_path(request.POST.get("next") or request.GET.get("next"))
    if dashboard_authorized(request):
        return redirect(target or "dashboard:home")

    form = DashboardLoginForm(request)
    retry_after = 0
    if request.method == "POST":
        retry_after = login_retry_after(request)
        if retry_after:
            form = DashboardLoginForm(request, initial={"username": request.POST.get("username", "")[:254]})
        else:
            form = DashboardLoginForm(request, data=request.POST)
            if form.is_valid():
                user = form.get_user()
                login(request, user)
                request.session.cycle_key()
                request.session[DASHBOARD_SESSION_KEY] = str(user.pk)
                request.session.set_expiry(0)
                return redirect(target or "dashboard:home")

    response = render(request, "dashboard/login.html", {
        "form": form, "next_url": target, "retry_after": retry_after,
    }, status=429 if retry_after else 200)
    if retry_after:
        response["Retry-After"] = str(retry_after)
    return response


@never_cache
@require_POST
@dashboard_required
def sign_out(request):
    logout(request)
    return redirect("dashboard:login")


@never_cache
@require_safe
@dashboard_required
def dashboard(request, section="home"):
    context = dashboard_context(section)
    return render(request, "dashboard/home.html" if context["page"] is None else "dashboard/section.html", context)


def dashboard_context(section):
    modules = [
        {"key": key, "label": label, "description": description, "url": reverse(f"dashboard:{key}")}
        for key, label, description in MODULES
    ]
    page = next((module for module in modules if module["key"] == section), None)
    return {"modules": modules, "section": section, "page": page}
