import os
import json

import httpx
from django.conf import settings


class SaleorError(RuntimeError):
    pass


class SaleorClient:
    def __init__(self, mapping):
        self.mapping = mapping
        self.url = mapping.cell.graphql_url
        self.token = os.environ.get(mapping.cell.token_env_var, "")

    def execute(self, query, variables=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = httpx.post(
                self.url,
                json={"query": query, "variables": variables or {}},
                headers=headers,
                timeout=settings.SALEOR_REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise SaleorError(f"Saleor returned HTTP {exc.response.status_code}") from exc
        except httpx.RequestError as exc:
            raise SaleorError("Saleor is unavailable: network error") from exc
        payload = response.json()
        if payload.get("errors"):
            raise SaleorError(payload["errors"][0].get("message", "Saleor query failed"))
        return payload["data"]

    def products(self, first=20):
        query = """
        query TenantProducts($channel: String!, $first: Int!) {
          products(channel: $channel, first: $first) {
            edges {
              node {
                id name slug
                variants {
                  id name sku
                  pricing { price { gross { amount currency } } }
                }
              }
            }
          }
        }
        """
        data = self.execute(
            query,
            {"channel": self.mapping.channel_slug, "first": min(max(first, 1), 100)},
        )
        return [edge["node"] for edge in data["products"]["edges"]]

    def checkout_create(self, lines, email=""):
        query = """
        mutation CreateCheckout($input: CheckoutCreateInput!) {
          checkoutCreate(input: $input) {
            checkout { id token email lines { id quantity variant { id name sku } } totalPrice { gross { amount currency } } }
            errors { field code message }
          }
        }
        """
        input_data = {
            "channel": self.mapping.channel_slug,
            "lines": [{"variantId": line["variant_id"], "quantity": line["quantity"]} for line in lines],
        }
        if email:
            input_data["email"] = email
        result = self.execute(query, {"input": input_data})["checkoutCreate"]
        self._raise_mutation_errors(result)
        return result["checkout"]

    def checkout_add_lines(self, checkout_id, lines):
        query = """
        mutation AddCheckoutLines($checkoutId: ID!, $lines: [CheckoutLineInput!]!) {
          checkoutLinesAdd(id: $checkoutId, lines: $lines) {
            checkout { id token email lines { id quantity variant { id name sku } } totalPrice { gross { amount currency } } }
            errors { field code message }
          }
        }
        """
        result = self.execute(query, {"checkoutId": checkout_id, "lines": [{"variantId": line["variant_id"], "quantity": line["quantity"]} for line in lines]})["checkoutLinesAdd"]
        self._raise_mutation_errors(result)
        return result["checkout"]

    def checkout(self, checkout_id):
        query = """
        query GetCheckout($id: ID!) {
          checkout(id: $id) {
            id token email
            lines { id quantity variant { id name sku } }
            totalPrice { gross { amount currency } }
            shippingMethods { id name price { amount currency } }
            availablePaymentGateways { id name }
          }
        }
        """
        return self.execute(query, {"id": checkout_id})["checkout"]

    def checkout_update_details(self, checkout_id, shipping_address, billing_address, email):
        query = """
        mutation UpdateCheckout($checkoutId: ID!, $shipping: AddressInput!, $billing: AddressInput!, $email: String!) {
          shipping: checkoutShippingAddressUpdate(checkoutId: $checkoutId, shippingAddress: $shipping) { errors { field code message } }
          billing: checkoutBillingAddressUpdate(checkoutId: $checkoutId, billingAddress: $billing) { errors { field code message } }
          contact: checkoutEmailUpdate(checkoutId: $checkoutId, email: $email) {
            checkout { shippingMethods { id name price { amount currency } } }
            errors { field code message }
          }
        }
        """
        result = self.execute(query, {"checkoutId": checkout_id, "shipping": shipping_address, "billing": billing_address, "email": email})
        errors = result["shipping"]["errors"] + result["billing"]["errors"] + result["contact"]["errors"]
        self._raise_errors(errors)
        return result["contact"]["checkout"]

    def checkout_select_delivery(self, checkout_id, delivery_method_id):
        query = """
        mutation SelectDelivery($checkoutId: ID!, $deliveryMethodId: ID!) {
          checkoutDeliveryMethodUpdate(id: $checkoutId, deliveryMethodId: $deliveryMethodId) {
            checkout { id shippingMethods { id name price { amount currency } } }
            errors { field code message }
          }
        }
        """
        result = self.execute(query, {"checkoutId": checkout_id, "deliveryMethodId": delivery_method_id})["checkoutDeliveryMethodUpdate"]
        self._raise_mutation_errors(result)
        return result["checkout"]

    def checkout_payment_create(self, checkout_id, gateway, amount, token=""):
        query = """
        mutation CreatePayment($checkoutId: ID!, $input: PaymentInput!) {
          checkoutPaymentCreate(checkoutId: $checkoutId, input: $input) {
            payment { id chargeStatus isActive }
            errors { field code message }
          }
        }
        """
        payment_input = {"gateway": gateway, "amount": amount}
        if token:
            payment_input["token"] = token
        result = self.execute(query, {"checkoutId": checkout_id, "input": payment_input})["checkoutPaymentCreate"]
        self._raise_mutation_errors(result)
        return result["payment"]

    def checkout_complete(self, checkout_id, payment_data=None):
        query = """
        mutation CompleteCheckout($checkoutId: ID!, $paymentData: JSONString) {
          checkoutComplete(checkoutId: $checkoutId, paymentData: $paymentData, storeSource: false) {
            order { id status userEmail }
            confirmationNeeded confirmationData
            errors { field code message }
          }
        }
        """
        serialized = json.dumps(payment_data) if payment_data else None
        result = self.execute(query, {"checkoutId": checkout_id, "paymentData": serialized})["checkoutComplete"]
        self._raise_mutation_errors(result)
        return result

    @staticmethod
    def _raise_mutation_errors(result):
        SaleorClient._raise_errors(result["errors"])

    @staticmethod
    def _raise_errors(errors):
        if errors:
            raise SaleorError(errors[0].get("message", "Saleor mutation failed"))

