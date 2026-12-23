from django.contrib import admin
from django.urls import include, path

from commerce import views


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("commerce.urls")),
    path("api/webhooks/saleor/", views.saleor_webhook, name="saleor-webhook"),
]

