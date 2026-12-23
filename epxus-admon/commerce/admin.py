from django.contrib import admin

from .models import Customer, SaleorCell, Tenant, TenantChannel, TenantCheckout


@admin.register(SaleorCell)
class SaleorCellAdmin(admin.ModelAdmin):
    list_display = ("name", "graphql_url", "is_active")
    list_filter = ("is_active",)


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "primary_domain", "is_active")
    search_fields = ("name", "slug", "primary_domain")
    list_filter = ("is_active",)


@admin.register(TenantChannel)
class TenantChannelAdmin(admin.ModelAdmin):
    list_display = ("tenant", "cell", "channel_slug", "saleor_channel_id")
    list_select_related = ("tenant", "cell")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("email", "tenant", "first_name", "last_name", "is_active")
    search_fields = ("email", "first_name", "last_name")
    list_filter = ("tenant", "is_active")


@admin.register(TenantCheckout)
class TenantCheckoutAdmin(admin.ModelAdmin):
    list_display = ("id", "tenant", "status", "saleor_order_id", "created_at")
    search_fields = ("id", "saleor_checkout_id", "saleor_order_id", "email")
    list_filter = ("tenant", "status")

