from unittest.mock import patch

from django.test import TestCase, override_settings

from commerce.models import Customer, SaleorCell, Tenant, TenantChannel, TenantCheckout
from commerce.views import _checkout_token


@override_settings(
    ALLOWED_HOSTS=["north.localhost", "south.localhost", "unknown.localhost"]
)
class TenantIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cell = SaleorCell.objects.create(name="cell-a", graphql_url="http://saleor/graphql/")
        cls.north = Tenant.objects.create(
            name="North", slug="north", primary_domain="north.localhost"
        )
        cls.south = Tenant.objects.create(
            name="South", slug="south", primary_domain="south.localhost"
        )
        TenantChannel.objects.create(tenant=cls.north, cell=cell, channel_slug="north")
        TenantChannel.objects.create(tenant=cls.south, cell=cell, channel_slug="south")

    def test_same_customer_email_is_allowed_in_different_tenants(self):
        Customer.objects.create(tenant=self.north, email="same@example.com")
        Customer.objects.create(tenant=self.south, email="same@example.com")
        self.assertEqual(Customer.objects.filter(email="same@example.com").count(), 2)

    def test_host_resolves_server_side_tenant(self):
        response = self.client.get("/api/store/context/", HTTP_HOST="north.localhost")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["tenant"]["slug"], "north")
        self.assertEqual(response.json()["commerce"]["channel"], "north")

    def test_unknown_tenant_is_rejected(self):
        response = self.client.get("/api/store/context/", HTTP_HOST="unknown.localhost")
        self.assertEqual(response.status_code, 404)

    @patch("commerce.saleor.httpx.post")
    def test_gateway_forces_resolved_channel(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {"data": {"products": {"edges": []}}}
        response = self.client.get(
            "/api/store/products/?channel=south",
            HTTP_HOST="north.localhost",
            HTTP_X_EPXUS_TENANT="south",
        )
        self.assertEqual(response.status_code, 200)
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["variables"]["channel"], "north")

    @patch("commerce.saleor.httpx.post")
    def test_checkout_create_forces_resolved_channel(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {
            "data": {
                "checkoutCreate": {
                    "checkout": {"id": "saleor-checkout-1", "token": "token-1", "email": ""},
                    "errors": [],
                }
            }
        }
        response = self.client.post(
            "/api/store/checkouts/",
            data={"lines": [{"variant_id": "variant-1", "quantity": 2}]},
            content_type="application/json",
            HTTP_HOST="north.localhost",
        )
        self.assertEqual(response.status_code, 201)
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["variables"]["input"]["channel"], "north")
        self.assertEqual(TenantCheckout.objects.get().tenant, self.north)

    def test_checkout_cannot_be_read_from_another_tenant(self):
        checkout = TenantCheckout.objects.create(
            tenant=self.north, saleor_checkout_id="saleor-checkout-1"
        )
        response = self.client.get(
            f"/api/store/checkouts/{checkout.id}/", HTTP_HOST="south.localhost"
        )
        self.assertEqual(response.status_code, 404)

    @patch("commerce.saleor.httpx.post")
    def test_checkout_details_use_saleor_checkout_and_persist_email(self, post):
        checkout = TenantCheckout.objects.create(
            tenant=self.north, saleor_checkout_id="saleor-checkout-2"
        )
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {
            "data": {
                "shipping": {"errors": []},
                "billing": {"errors": []},
                "contact": {"checkout": {"shippingMethods": [{"id": "ship-1", "name": "Local"}]}, "errors": []},
            }
        }
        response = self.client.post(
            f"/api/store/checkouts/{checkout.id}/details/",
            data={
                "email": "buyer@example.com",
                "shipping_address": {
                    "firstName": "Buyer", "lastName": "North",
                    "streetAddress1": "Calle 1", "city": "Monterrey",
                    "postalCode": "64000", "country": "MX",
                },
            },
            content_type="application/json",
            HTTP_HOST="north.localhost",
            HTTP_X_EPXUS_CHECKOUT_TOKEN=_checkout_token(checkout),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["shipping_methods"][0]["id"], "ship-1")
        self.assertEqual(TenantCheckout.objects.get(pk=checkout.pk).email, "buyer@example.com")
        self.assertEqual(post.call_args.kwargs["json"]["variables"]["checkoutId"], "saleor-checkout-2")

    @patch("commerce.saleor.httpx.post")
    def test_checkout_completion_persists_order(self, post):
        checkout = TenantCheckout.objects.create(
            tenant=self.north, saleor_checkout_id="saleor-checkout-3"
        )
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {
            "data": {
                "checkoutComplete": {
                    "order": {"id": "order-1", "status": "UNFULFILLED", "userEmail": "buyer@example.com"},
                    "confirmationNeeded": False,
                    "confirmationData": None,
                    "errors": [],
                }
            }
        }
        response = self.client.post(
            f"/api/store/checkouts/{checkout.id}/complete/",
            data={}, content_type="application/json", HTTP_HOST="north.localhost",
            HTTP_X_EPXUS_CHECKOUT_TOKEN=_checkout_token(checkout),
        )
        self.assertEqual(response.status_code, 200)
        saved = TenantCheckout.objects.get(pk=checkout.pk)
        self.assertEqual(saved.saleor_order_id, "order-1")
        self.assertEqual(saved.status, "UNFULFILLED")

