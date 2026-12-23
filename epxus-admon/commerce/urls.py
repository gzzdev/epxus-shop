from django.urls import path

from . import views


urlpatterns = [
    path("health/", views.health, name="health"),
    path("store/context/", views.tenant_context, name="tenant-context"),
    path("store/products/", views.products, name="products"),
    path("store/customers/register/", views.customer_register, name="customer-register"),
    path("store/customers/login/", views.customer_login, name="customer-login"),
    path("store/customers/me/", views.customer_me, name="customer-me"),
    path("store/checkouts/", views.checkout_create, name="checkout-create"),
    path("store/checkouts/<uuid:checkout_id>/", views.checkout_detail, name="checkout-detail"),
    path("store/checkouts/<uuid:checkout_id>/lines/", views.checkout_add_lines, name="checkout-add-lines"),
    path("store/checkouts/<uuid:checkout_id>/details/", views.checkout_update, name="checkout-update"),
    path("store/checkouts/<uuid:checkout_id>/shipping/", views.checkout_shipping, name="checkout-shipping"),
    path("store/checkouts/<uuid:checkout_id>/payment/", views.checkout_payment, name="checkout-payment"),
    path("store/checkouts/<uuid:checkout_id>/complete/", views.checkout_complete, name="checkout-complete"),
    path("webhooks/saleor/", views.saleor_webhook, name="saleor-webhook"),
]

