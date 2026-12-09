from django.urls import path

from . import dashboard_views as views
from . import dashboard_products as products
from . import dashboard_taxonomy as taxonomy


app_name = "dashboard"

urlpatterns = [
    path("", views.dashboard, name="home"),
    path("login/", views.sign_in, name="login"),
    path("logout/", views.sign_out, name="logout"),
    path("products/", products.product_list, name="products"),
    path("products/add/", products.product_editor, name="product_add"),
    path("products/<int:pk>/", products.product_editor, name="product_edit"),
    path("products/<int:pk>/archive/", products.product_archive, name="product_archive"),
    path("products/<int:pk>/restore/", products.product_archive, {"restore": True}, name="product_restore"),
    path("products/options/size/", products.product_option, {"kind": "size"}, name="product_size_add"),
    path("products/options/colour/", products.product_option, {"kind": "colour"}, name="product_colour_add"),
    path("orders/", views.dashboard, {"section": "orders"}, name="orders"),
    path("customers/", views.dashboard, {"section": "customers"}, name="customers"),
]

for prefix, kind in (
    ("categories/", "categories"),
    ("categories/subcategories/", "subcategories"),
    ("categories/sizes/", "sizes"),
    ("categories/colours/", "colours"),
):
    urlpatterns += [
        path(prefix, taxonomy.taxonomy_list, {"kind": kind}, name=kind),
        path(f"{prefix}add/", taxonomy.taxonomy_editor, {"kind": kind}, name=f"{kind}_add"),
        path(f"{prefix}<int:pk>/edit/", taxonomy.taxonomy_editor, {"kind": kind}, name=f"{kind}_edit"),
        path(f"{prefix}<int:pk>/delete/", taxonomy.taxonomy_delete, {"kind": kind}, name=f"{kind}_delete"),
    ]
