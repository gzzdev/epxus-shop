import uuid

from django.db import models


class SaleorCell(models.Model):
    name = models.CharField(max_length=100, unique=True)
    graphql_url = models.URLField(unique=True)
    token_env_var = models.CharField(
        max_length=100,
        default="SALEOR_APP_TOKEN",
        help_text="Environment variable containing this cell's Saleor app token.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    slug = models.SlugField(unique=True)
    primary_domain = models.CharField(max_length=255, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class TenantChannel(models.Model):
    tenant = models.OneToOneField(
        Tenant, on_delete=models.CASCADE, related_name="saleor_mapping"
    )
    cell = models.ForeignKey(
        SaleorCell, on_delete=models.PROTECT, related_name="tenant_channels"
    )
    channel_slug = models.SlugField()
    saleor_channel_id = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("cell", "channel_slug"), name="unique_channel_per_cell"
            )
        ]

    def __str__(self):
        return f"{self.tenant.slug} -> {self.cell.name}/{self.channel_slug}"


class Customer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="customers")
    email = models.EmailField()
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    password_hash = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "email"), name="unique_customer_email_per_tenant"
            )
        ]

    def __str__(self):
        return f"{self.email} ({self.tenant.slug})"


class TenantCheckout(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="checkouts")
    customer = models.ForeignKey(
        Customer,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="checkouts",
    )
    saleor_checkout_id = models.CharField(max_length=255, unique=True)
    saleor_checkout_token = models.CharField(max_length=255, blank=True)
    saleor_order_id = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=40, default="OPEN")
    email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.tenant.slug}/{self.id}"


class CheckoutIdempotencyKey(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="checkout_idempotency_keys")
    key = models.CharField(max_length=255)
    operation = models.CharField(max_length=80)
    checkout = models.ForeignKey(TenantCheckout, on_delete=models.CASCADE, related_name="idempotency_keys")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "key", "operation"),
                name="unique_checkout_idempotency_key",
            )
        ]

