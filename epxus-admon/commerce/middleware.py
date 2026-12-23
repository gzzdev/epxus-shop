from django.http import JsonResponse
from django.conf import settings

from .models import Tenant


class TenantResolutionMiddleware:
    """Resolve tenant server-side from host or a development-only explicit header."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tenant = None
        if request.path.startswith("/api/store/"):
            host = request.get_host().split(":", 1)[0].lower()
            tenant_slug = (
                request.headers.get("X-Epxus-Tenant")
                if settings.ALLOW_TENANT_HEADER
                else None
            )
            lookup = {"slug": tenant_slug} if tenant_slug else {"primary_domain": host}
            request.tenant = Tenant.objects.filter(is_active=True, **lookup).first()
            if request.tenant is None:
                return JsonResponse({"error": "tenant_not_found"}, status=404)
        return self.get_response(request)

