from unittest.mock import patch

from django.test import TestCase, override_settings

from commerce.models import (
    CheckoutIdempotencyKey,
    Customer,
    SaleorCell,
    Tenant,
    TenantChannel,
    TenantCheckout,
)
from commerce.views import _customer_token


@override_settings(ALLOWED_HOSTS=["north.localhost", "south.localhost"])
class CustomerIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cell = SaleorCell.objects.create(
            name="cell-a",
            graphql_url="http://saleor/graphql/",
        )
        cls.north = Tenant.objects.create(
            name="North",
            slug="north",
            primary_domain="north.localhost",
        )
        cls.south = Tenant.objects.create(
            name="South",
            slug="south",
            primary_domain="south.localhost",
        )
        TenantChannel.objects.create(tenant=cls.north, cell=cell, channel_slug="north")
        TenantChannel.objects.create(tenant=cls.south, cell=cell, channel_slug="south")

    def test_same_email_can_register_in_different_tenants(self):
        payload = {
            "email": "shared@example.com",
            "password": "secure-pass-123",
            "first_name": "Shared",
        }
        north = self.client.post(
            "/api/store/customers/register/",
            data=payload,
            content_type="application/json",
            HTTP_HOST="north.localhost",
        )
        south = self.client.post(
            "/api/store/customers/register/",
            data=payload,
            content_type="application/json",
            HTTP_HOST="south.localhost",
        )
        self.assertEqual(north.status_code, 201)
        self.assertEqual(south.status_code, 201)
        self.assertEqual(Customer.objects.filter(email="shared@example.com").count(), 2)

    def test_customer_token_cannot_cross_tenants(self):
        customer = Customer.objects.create(
            tenant=self.north,
            email="north@example.com",
            password_hash="!",
        )
        response = self.client.get(
            "/api/store/customers/me/",
            HTTP_HOST="south.localhost",
            HTTP_AUTHORIZATION=f"Bearer {_customer_token(customer)}",
        )
        self.assertEqual(response.status_code, 401)

    def test_login_is_scoped_to_resolved_tenant(self):
        registration = self.client.post(
            "/api/store/customers/register/",
            data={"email": "north@example.com", "password": "secure-pass-123"},
            content_type="application/json",
            HTTP_HOST="north.localhost",
        )
        self.assertEqual(registration.status_code, 201)
        south_login = self.client.post(
            "/api/store/customers/login/",
            data={"email": "north@example.com", "password": "secure-pass-123"},
            content_type="application/json",
            HTTP_HOST="south.localhost",
        )
        self.assertEqual(south_login.status_code, 401)

    def test_duplicate_customer_in_same_tenant_is_rejected(self):
        payload = {"email": "repeat@example.com", "password": "secure-pass-123"}
        first = self.client.post(
            "/api/store/customers/register/",
            data=payload,
            content_type="application/json",
            HTTP_HOST="north.localhost",
        )
        second = self.client.post(
            "/api/store/customers/register/",
            data=payload,
            content_type="application/json",
            HTTP_HOST="north.localhost",
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)

    @patch("commerce.saleor.httpx.post")
    def test_authenticated_checkout_uses_customer_email(self, post):
        customer = Customer.objects.create(
            tenant=self.north,
            email="buyer@example.com",
            password_hash="!",
        )
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {
            "data": {
                "checkoutCreate": {
                    "checkout": {
                        "id": "saleor-checkout-customer",
                        "token": "token-customer",
                        "email": customer.email,
                    },
                    "errors": [],
                }
            }
        }
        response = self.client.post(
            "/api/store/checkouts/",
            data={
                "email": "spoofed@example.com",
                "lines": [{"variant_id": "variant-1", "quantity": 1}],
            },
            content_type="application/json",
            HTTP_HOST="north.localhost",
            HTTP_AUTHORIZATION=f"Bearer {_customer_token(customer)}",
        )
        self.assertEqual(response.status_code, 201)
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["variables"]["input"]["email"], customer.email)
        self.assertEqual(TenantCheckout.objects.get().customer, customer)

    def test_idempotent_retry_returns_checkout_access_token(self):
        checkout = TenantCheckout.objects.create(
            tenant=self.north,
            saleor_checkout_id="saleor-checkout-idempotent",
        )
        CheckoutIdempotencyKey.objects.create(
            tenant=self.north,
            key="create-1",
            operation="create",
            checkout=checkout,
        )
        response = self.client.post(
            "/api/store/checkouts/",
            data={"lines": [{"variant_id": "variant-1", "quantity": 1}]},
            content_type="application/json",
            HTTP_HOST="north.localhost",
            HTTP_IDEMPOTENCY_KEY="create-1",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["access_token"])
