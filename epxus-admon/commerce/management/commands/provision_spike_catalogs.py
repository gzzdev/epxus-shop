import os

import httpx
from django.core.management.base import BaseCommand, CommandError

from commerce.models import SaleorCell, TenantChannel


FIND_FIXTURES = """
query FindFixtures($productTypeSlug: String!, $categorySlug: String!, $productSlug: String!, $channel: String!) {
  productTypes(first: 1, filter: {search: $productTypeSlug}) { edges { node { id slug } } }
  categories(first: 1, filter: {search: $categorySlug}) { edges { node { id slug } } }
  products(first: 10, where: {slug: {eq: $productSlug}}) {
    edges { node { id slug variants { id sku } } }
  }
  product(slug: $productSlug, channel: $channel) {
    id
    slug
    variants { id sku }
  }
}
"""

PRODUCT_TYPE_CREATE = """
mutation ProductTypeCreate($input: ProductTypeInput!) {
  productTypeCreate(input: $input) {
    productType { id slug }
    errors { field message code }
  }
}
"""

CATEGORY_CREATE = """
mutation CategoryCreate($input: CategoryInput!) {
  categoryCreate(input: $input) {
    category { id slug }
    errors { field message code }
  }
}
"""

PRODUCT_CREATE = """
mutation ProductCreate($input: ProductCreateInput!) {
  productCreate(input: $input) {
    product { id slug }
    errors { field message code }
  }
}
"""

VARIANT_CREATE = """
mutation VariantCreate($input: ProductVariantCreateInput!) {
  productVariantCreate(input: $input) {
    productVariant { id sku }
    errors { field message code }
  }
}
"""

VARIANT_CHANNEL_CREATE = """
mutation VariantChannelCreate($id: ID!, $input: [ProductVariantChannelListingAddInput!]!) {
  productVariantChannelListingUpdate(id: $id, input: $input) {
    variant { id }
    errors { field message code }
  }
}
"""

PRODUCT_CHANNEL_UPDATE = """
mutation ProductChannelUpdate($id: ID!, $input: ProductChannelListingUpdateInput!) {
  productChannelListingUpdate(id: $id, input: $input) {
    product { id }
    errors { field message code }
  }
}
"""


class Command(BaseCommand):
    help = "Create one isolated demonstration product for every spike tenant."

    def add_arguments(self, parser):
        parser.add_argument("--cell", default="local-cell-a")

    def handle(self, *args, **options):
        token = os.environ.get("SALEOR_APP_TOKEN")
        if not token:
            raise CommandError("SALEOR_APP_TOKEN is required")
        try:
            cell = SaleorCell.objects.get(name=options["cell"], is_active=True)
        except SaleorCell.DoesNotExist as exc:
            raise CommandError(f"Active Saleor cell {options['cell']!r} was not found") from exc

        mappings = TenantChannel.objects.select_related("tenant").filter(cell=cell)
        for index, mapping in enumerate(mappings.order_by("channel_slug"), start=1):
            self._provision_tenant(cell.graphql_url, token, mapping, index)
        self.stdout.write(self.style.SUCCESS("Spike catalogs are provisioned."))

    def _provision_tenant(self, url, token, mapping, index):
        product_type_slug = "epxus-spike-product"
        category_slug = f"epxus-{mapping.tenant.slug}"
        product_slug = f"producto-{mapping.tenant.slug}"
        variables = {
            "productTypeSlug": product_type_slug,
            "categorySlug": category_slug,
            "productSlug": product_slug,
            "channel": mapping.channel_slug,
        }
        fixtures = self._graphql(url, token, FIND_FIXTURES, variables)

        product_type = self._first(fixtures["productTypes"])
        if product_type is None:
            product_type = self._mutation(
                url,
                token,
                PRODUCT_TYPE_CREATE,
                "productTypeCreate",
                "productType",
                {
                    "input": {
                        "name": "Producto Epxus Spike",
                        "slug": product_type_slug,
                        "kind": "NORMAL",
                        "isShippingRequired": False,
                        "isDigital": False,
                    }
                },
            )

        category = self._first(fixtures["categories"])
        if category is None:
            category = self._mutation(
                url,
                token,
                CATEGORY_CREATE,
                "categoryCreate",
                "category",
                {"input": {"name": f"Catálogo {mapping.tenant.name}", "slug": category_slug}},
            )

        product = fixtures["product"] or self._find_product(fixtures["products"], product_slug)
        if product is None:
            product = self._create_or_find_product(
                url, token, mapping, product_type["id"], category["id"], product_slug
            )
            product["variants"] = []

        variants = product.get("variants", [])
        if variants:
            variant = variants[0]
        else:
            variant = self._mutation(
                url,
                token,
                VARIANT_CREATE,
                "productVariantCreate",
                "productVariant",
                {
                    "input": {
                        "product": product["id"],
                        "attributes": [],
                        "name": "Única",
                        "sku": f"SPIKE-{mapping.tenant.slug.upper()}",
                        "trackInventory": False,
                    }
                },
            )

        self._mutation(
            url,
            token,
            PRODUCT_CHANNEL_UPDATE,
            "productChannelListingUpdate",
            "product",
            {
                "id": product["id"],
                "input": {
                    "updateChannels": [
                        {
                            "channelId": mapping.saleor_channel_id,
                            "isPublished": True,
                            "visibleInListings": True,
                            "isAvailableForPurchase": True,
                            "addVariants": [variant["id"]],
                        }
                    ]
                },
            },
        )
        self._mutation(
            url,
            token,
            VARIANT_CHANNEL_CREATE,
            "productVariantChannelListingUpdate",
            "variant",
            {
                "id": variant["id"],
                "input": [
                    {
                        "channelId": mapping.saleor_channel_id,
                        "price": str(100 * index),
                        "isAvailableForPurchase": True,
                    }
                ],
            },
            allow_already_exists=True,
        )
        self.stdout.write(f"Provisioned {product_slug} in {mapping.channel_slug}")

    def _first(self, connection):
        edges = connection["edges"]
        return edges[0]["node"] if edges else None

    def _find_product(self, connection, slug):
        for edge in connection["edges"]:
            if edge["node"]["slug"] == slug:
                return edge["node"]
        return None

    def _create_or_find_product(self, url, token, mapping, product_type_id, category_id, slug):
        variables = {
            "input": {
                "name": f"Producto exclusivo {mapping.tenant.name}",
                "slug": slug,
                "productType": product_type_id,
                "category": category_id,
                "externalReference": f"epxus:{mapping.tenant.id}:spike-product",
            }
        }
        result = self._graphql(url, token, PRODUCT_CREATE, variables)["productCreate"]
        if not result["errors"]:
            return result["product"]
        if any(error.get("code") == "UNIQUE" for error in result["errors"]):
            fixtures = self._graphql(
                url,
                token,
                FIND_FIXTURES,
                {
                    "productTypeSlug": "epxus-spike-product",
                    "categorySlug": f"epxus-{mapping.tenant.slug}",
                    "productSlug": slug,
                    "channel": mapping.channel_slug,
                },
            )
            product = self._find_product(fixtures["products"], slug)
            if product:
                return product
        raise CommandError(f"productCreate failed: {result['errors']}")

    def _mutation(
        self, url, token, query, operation, object_key, variables, allow_already_exists=False
    ):
        result = self._graphql(url, token, query, variables)[operation]
        errors = result["errors"]
        if errors and not (
            allow_already_exists
            and all(error.get("code") in {"ALREADY_EXISTS", "DUPLICATED_INPUT_ITEM"} for error in errors)
        ):
            raise CommandError(f"{operation} failed: {errors}")
        return result.get(object_key)

    def _graphql(self, url, token, query, variables):
        try:
            response = httpx.post(
                url,
                json={"query": query, "variables": variables},
                headers={"Authorization": f"Bearer {token}"},
                timeout=15,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:1000].replace("\n", " ")
            raise CommandError(
                f"Saleor returned HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except httpx.RequestError as exc:
            raise CommandError("Saleor is unavailable: network error") from exc
        payload = response.json()
        if payload.get("errors"):
            raise CommandError(f"Saleor GraphQL error: {payload['errors'][0]['message']}")
        return payload["data"]

