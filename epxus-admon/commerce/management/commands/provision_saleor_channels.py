import os

import httpx
from django.core.management.base import BaseCommand, CommandError

from commerce.models import SaleorCell, TenantChannel


TOKEN_CREATE = """
mutation TokenCreate($email: String!, $password: String!) {
  tokenCreate(email: $email, password: $password) {
    token
    errors { field message code }
  }
}
"""

CHANNELS = """
query Channels {
  channels { id name slug currencyCode }
}
"""

CHANNEL_CREATE = """
mutation ChannelCreate($input: ChannelCreateInput!) {
  channelCreate(input: $input) {
    channel { id name slug currencyCode }
    errors { field message code }
  }
}
"""


class Command(BaseCommand):
    help = "Idempotently create the configured Epxus tenant channels in Saleor."

    def add_arguments(self, parser):
        parser.add_argument("--cell", default="local-cell-a")
        parser.add_argument("--currency", default="MXN")
        parser.add_argument("--country", default="MX")

    def handle(self, *args, **options):
        token = os.environ.get("SALEOR_APP_TOKEN")
        email = os.environ.get("SALEOR_ADMIN_EMAIL")
        password = os.environ.get("SALEOR_ADMIN_PASSWORD")
        if not token and (not email or not password):
            raise CommandError(
                "SALEOR_APP_TOKEN or Saleor administrator credentials are required"
            )

        try:
            cell = SaleorCell.objects.get(name=options["cell"], is_active=True)
        except SaleorCell.DoesNotExist as exc:
            raise CommandError(f"Active Saleor cell {options['cell']!r} was not found") from exc

        if not token:
            token = self._authenticate(cell.graphql_url, email, password)
        existing = {
            channel["slug"]: channel
            for channel in self._graphql(cell.graphql_url, CHANNELS, token)["channels"]
        }

        mappings = TenantChannel.objects.select_related("tenant").filter(cell=cell)
        for mapping in mappings:
            channel = existing.get(mapping.channel_slug)
            if channel is None:
                result = self._graphql(
                    cell.graphql_url,
                    CHANNEL_CREATE,
                    token,
                    {
                        "input": {
                            "name": mapping.tenant.name,
                            "slug": mapping.channel_slug,
                            "currencyCode": options["currency"],
                            "defaultCountry": options["country"],
                            "isActive": True,
                        }
                    },
                )["channelCreate"]
                if result["errors"]:
                    raise CommandError(
                        f"Could not create {mapping.channel_slug}: {result['errors']}"
                    )
                channel = result["channel"]
                self.stdout.write(f"Created channel {mapping.channel_slug}")
            else:
                self.stdout.write(f"Channel {mapping.channel_slug} already exists")

            if mapping.saleor_channel_id != channel["id"]:
                mapping.saleor_channel_id = channel["id"]
                mapping.save(update_fields=("saleor_channel_id",))

        self.stdout.write(self.style.SUCCESS("Saleor channels are provisioned."))

    def _authenticate(self, url, email, password):
        data = self._graphql(
            url, TOKEN_CREATE, "", {"email": email, "password": password}
        )["tokenCreate"]
        if data["errors"] or not data["token"]:
            raise CommandError("Saleor authentication failed")
        return data["token"]

    def _graphql(self, url, query, token, variables=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            response = httpx.post(
                url,
                json={"query": query, "variables": variables or {}},
                headers=headers,
                timeout=15,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise CommandError(f"Saleor returned HTTP {exc.response.status_code}") from exc
        except httpx.RequestError as exc:
            raise CommandError("Saleor is unavailable: network error") from exc
        payload = response.json()
        if payload.get("errors"):
            raise CommandError(f"Saleor GraphQL error: {payload['errors'][0]['message']}")
        return payload["data"]

