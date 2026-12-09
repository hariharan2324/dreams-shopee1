from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    # Catalogue
    path("shop/", views.product_list, name="shop"),
    path("shop/<slug:category>/", views.product_list, name="shop_category"),
    path(
        "shop/<slug:category>/<slug:subcategory>/",
        views.product_list,
        name="shop_subcategory",
    ),
    path("new-arrivals/", views.product_list, {"mode": "new"}, name="shop_new"),
    path("sale/", views.product_list, {"mode": "sale"}, name="shop_sale"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    # Cart & wishlist
    path("cart/", views.cart, name="cart"),
    path("cart/add/", views.cart_add, name="cart_add"),
    path("cart/update/", views.cart_update, name="cart_update"),
    path("cart/remove/", views.cart_remove, name="cart_remove"),
    path("wishlist/", views.wishlist, name="wishlist"),
    path("wishlist/toggle/", views.wishlist_toggle, name="wishlist_toggle"),
    path("wishlist/remove/", views.wishlist_remove, name="wishlist_remove"),
    path("wishlist/move/", views.wishlist_move, name="wishlist_move"),
    # Account
    path("login/", views.login_page, name="login"),
    path("logout/", views.logout_page, name="logout"),
    path("register/", views.register_page, name="register"),
    path("account/", views.account, name="account"),
    path("account/addresses/add/", views.address_editor, name="address_add"),
    path("account/addresses/<str:pk>/edit/", views.address_editor, name="address_edit"),
    path("account/addresses/<str:pk>/remove/", views.address_action, {"action": "delete"}, name="address_delete"),
    path("account/addresses/<str:pk>/default/", views.address_action, {"action": "default"}, name="address_default"),
    path("password-reset/", views.PasswordResetRequestView.as_view(), name="password_reset"),
    path("password-reset/sent/", views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("password-reset/complete/", views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path(
        "password-reset/<str:uidb64>/<str:token>/",
        views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path("verify-email/resend/", views.resend_verification, name="resend_verification"),
    path("verify-email/<str:token>/", views.verify_email, name="verify_email"),
    path("track-order/", views.track_order, name="track_order"),
    path("orders/<str:order_number>/cancel/", views.cancel_order, name="cancel_order"),
    # Checkout
    path("checkout/", views.checkout, name="checkout"),
    path("order-confirmation/", views.order_confirmation, name="order_confirmation"),
    # Information pages
    path("contact/", views.contact, name="contact"),
    path("faq/", views.faq, name="faq"),
    path("about/", views.about, name="about"),
    path("<slug:slug>/", views.policy, name="policy"),
]
