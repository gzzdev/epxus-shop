from django.core.management.base import BaseCommand

from commerce.models import Customer, SaleorCell, Tenant, TenantChannel


class Command(BaseCommand):
    help = "Create two local tenants mapped to isolated Saleor channels."

    def handle(self, *args, **options):
        cell, _ = SaleorCell.objects.update_or_create(
            name="local-cell-a",
            defaults={"graphql_url": "http://api:8000/graphql/", "is_active": True},
        )
        fixtures = (
            ("Tienda Norte", "tienda-norte", "norte.localhost"),
            ("Tienda Sur", "tienda-sur", "sur.localhost"),
        )
        for name, slug, domain in fixtures:
            tenant, _ = Tenant.objects.update_or_create(
                slug=slug,
                defaults={"name": name, "primary_domain": domain, "is_active": True},
            )
            TenantChannel.objects.update_or_create(
                tenant=tenant,
                defaults={"cell": cell, "channel_slug": slug},
            )
            Customer.objects.get_or_create(
                tenant=tenant,
                email="cliente@example.com",
                defaults={"first_name": "Cliente", "last_name": name.split()[-1]},
            )
        self.stdout.write(self.style.SUCCESS("Spike tenants created."))

