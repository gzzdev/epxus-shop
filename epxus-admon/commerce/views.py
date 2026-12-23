import json
import hashlib
import hmac
from decimal import Decimal, InvalidOperation

from django.http import JsonResponse
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.core import signing
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import CheckoutIdempotencyKey, Customer, TenantCheckout
from .saleor import SaleorClient, SaleorError


@require_GET
def health(request):
    return JsonResponse({"status": "ok", "service": "epxus-admon"})


@require_GET
def tenant_context(request):
    mapping = request.tenant.saleor_mapping
    return JsonResponse(
        {
            "tenant": {
                "id": str(request.tenant.id),
                "slug": request.tenant.slug,
                "name": request.tenant.name,
            },
            "commerce": {"cell": mapping.cell.name, "channel": mapping.channel_slug},
        }
    )


@require_GET
def products(request):
    try:
        first = int(request.GET.get("first", "20"))
        items = SaleorClient(request.tenant.saleor_mapping).products(first=first)
    except (ValueError, TypeError):
        return JsonResponse({"error": "invalid_first"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"results": items})


def _customer_token(customer):
    return signing.TimestampSigner(salt="epxus-customer").sign_object(
        {"customer": str(customer.id), "tenant": str(customer.tenant_id)}
    )


def _authenticated_customer(request, required=False):
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return JsonResponse({"error": "customer_unauthorized"}, status=401) if required else None
    try:
        data = signing.TimestampSigner(salt="epxus-customer").unsign_object(
            authorization[7:], max_age=settings.CUSTOMER_TOKEN_MAX_AGE
        )
        customer = Customer.objects.get(
            id=data.get("customer"),
            tenant=request.tenant,
            is_active=True,
        )
    except (
        Customer.DoesNotExist,
        signing.BadSignature,
        signing.SignatureExpired,
        TypeError,
        ValueError,
    ):
        return JsonResponse({"error": "customer_unauthorized"}, status=401)
    if data.get("tenant") != str(request.tenant.id):
        return JsonResponse({"error": "customer_unauthorized"}, status=401)
    return customer


@csrf_exempt
@require_POST
def customer_register(request):
    try:
        payload = _json_body(request)
        email = payload["email"].strip().lower()
        password = payload["password"]
        if not email or "@" not in email or not isinstance(password, str) or len(password) < 8:
            raise ValueError("valid email and password of at least 8 characters required")
        with transaction.atomic():
            customer = Customer.objects.create(
                tenant=request.tenant,
                email=email,
                first_name=str(payload.get("first_name", "")).strip(),
                last_name=str(payload.get("last_name", "")).strip(),
                password_hash=make_password(password),
            )
    except IntegrityError:
        return JsonResponse({"error": "customer_already_exists"}, status=409)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_customer"}, status=400)
    return JsonResponse(
        {
            "customer": {"id": str(customer.id), "email": customer.email},
            "access_token": _customer_token(customer),
        },
        status=201,
    )


@csrf_exempt
@require_POST
def customer_login(request):
    try:
        payload = _json_body(request)
        email = payload["email"].strip().lower()
        password = payload["password"]
        customer = Customer.objects.get(tenant=request.tenant, email=email, is_active=True)
        if not check_password(password, customer.password_hash):
            raise Customer.DoesNotExist
    except (Customer.DoesNotExist, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_credentials"}, status=401)
    return JsonResponse(
        {
            "customer": {
                "id": str(customer.id),
                "email": customer.email,
                "first_name": customer.first_name,
                "last_name": customer.last_name,
            },
            "access_token": _customer_token(customer),
        }
    )


@require_GET
def customer_me(request):
    customer = _authenticated_customer(request, required=True)
    if isinstance(customer, JsonResponse):
        return customer
    return JsonResponse(
        {
            "id": str(customer.id),
            "email": customer.email,
            "first_name": customer.first_name,
            "last_name": customer.last_name,
        }
    )


def _parse_lines(request):
    payload = json.loads(request.body or "{}")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ValueError("lines must be a non-empty list")
    normalized = []
    for line in lines:
        variant_id = line.get("variant_id")
        quantity = line.get("quantity")
        if not variant_id or not isinstance(quantity, int) or quantity < 1:
            raise ValueError("each line needs variant_id and a positive integer quantity")
        normalized.append({"variant_id": variant_id, "quantity": quantity})
    return normalized, payload.get("email", "")


@csrf_exempt
@require_POST
def checkout_create(request):
    try:
        lines, email = _parse_lines(request)
        customer = _authenticated_customer(request)
        if isinstance(customer, JsonResponse):
            return customer
        if customer:
            email = customer.email
        idempotency_key = request.headers.get("Idempotency-Key", "")
        if len(idempotency_key) > 255:
            raise ValueError("Idempotency-Key is too long")
        if idempotency_key:
            previous = CheckoutIdempotencyKey.objects.filter(
                tenant=request.tenant, key=idempotency_key, operation="create"
            ).select_related("checkout").first()
            if previous:
                return JsonResponse(
                    {
                        "id": str(previous.checkout.id),
                        "email": previous.checkout.email,
                        "access_token": _checkout_token(previous.checkout),
                    },
                    status=200,
                )
        checkout = SaleorClient(request.tenant.saleor_mapping).checkout_create(lines, email)
        local_checkout = TenantCheckout.objects.create(
            tenant=request.tenant,
            saleor_checkout_id=checkout["id"],
            saleor_checkout_token=checkout.get("token", ""),
            email=checkout.get("email") or email,
            customer=customer,
        )
        if idempotency_key:
            CheckoutIdempotencyKey.objects.create(
                tenant=request.tenant, key=idempotency_key, operation="create", checkout=local_checkout
            )
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_checkout"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse(
        {"id": str(local_checkout.id), "email": local_checkout.email, "access_token": _checkout_token(local_checkout)},
        status=201,
    )


@require_GET
def checkout_detail(request, checkout_id):
    local_checkout = _local_checkout(request, checkout_id)
    if isinstance(local_checkout, JsonResponse):
        return local_checkout
    try:
        checkout = SaleorClient(request.tenant.saleor_mapping).checkout(local_checkout.saleor_checkout_id)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"id": str(local_checkout.id), "checkout": checkout})


@csrf_exempt
@require_POST
def checkout_add_lines(request, checkout_id):
    local_checkout = _local_checkout(request, checkout_id)
    if isinstance(local_checkout, JsonResponse):
        return local_checkout
    try:
        lines, _ = _parse_lines(request)
        checkout = SaleorClient(request.tenant.saleor_mapping).checkout_add_lines(local_checkout.saleor_checkout_id, lines)
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_checkout"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"id": str(local_checkout.id), "checkout": checkout})


def _local_checkout(request, checkout_id):
    local_checkout = get_object_or_404(TenantCheckout, id=checkout_id, tenant=request.tenant)
    token = request.headers.get("X-Epxus-Checkout-Token", "")
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        token = authorization[7:]
    try:
        data = signing.TimestampSigner(salt="epxus-checkout").unsign_object(
            token, max_age=settings.CHECKOUT_TOKEN_MAX_AGE
        )
    except (signing.BadSignature, signing.SignatureExpired, ValueError):
        return JsonResponse({"error": "checkout_unauthorized"}, status=401)
    if data.get("checkout") != str(local_checkout.id) or data.get("tenant") != str(request.tenant.id):
        return JsonResponse({"error": "checkout_unauthorized"}, status=401)
    return local_checkout


def _checkout_token(local_checkout):
    return signing.TimestampSigner(salt="epxus-checkout").sign_object(
        {"checkout": str(local_checkout.id), "tenant": str(local_checkout.tenant_id)}
    )


def _json_body(request):
    payload = json.loads(request.body or "{}")
    if not isinstance(payload, dict):
        raise ValueError("JSON object required")
    return payload


@csrf_exempt
@require_POST
def checkout_update(request, checkout_id):
    local_checkout = _local_checkout(request, checkout_id)
    if isinstance(local_checkout, JsonResponse):
        return local_checkout
    try:
        payload = _json_body(request)
        address = payload["shipping_address"]
        billing = payload.get("billing_address", address)
        email = payload["email"]
        if not isinstance(address, dict) or not isinstance(billing, dict) or not email:
            raise ValueError("shipping_address, billing_address and email are required")
        if local_checkout.customer_id and email.lower() != local_checkout.customer.email.lower():
            raise ValueError("authenticated checkout email cannot be changed")
        result = SaleorClient(request.tenant.saleor_mapping).checkout_update_details(
            local_checkout.saleor_checkout_id, address, billing, email
        )
        local_checkout.email = email.lower()
        local_checkout.save(update_fields=("email", "updated_at"))
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_checkout_details"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"id": str(local_checkout.id), "shipping_methods": result["shippingMethods"]})


@csrf_exempt
@require_POST
def checkout_shipping(request, checkout_id):
    local_checkout = _local_checkout(request, checkout_id)
    if isinstance(local_checkout, JsonResponse):
        return local_checkout
    try:
        payload = _json_body(request)
        method_id = payload["delivery_method_id"]
        if not method_id:
            raise ValueError("delivery_method_id is required")
        result = SaleorClient(request.tenant.saleor_mapping).checkout_select_delivery(
            local_checkout.saleor_checkout_id, method_id
        )
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_delivery_method"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"id": str(local_checkout.id), "checkout": result})


@csrf_exempt
@require_POST
def checkout_payment(request, checkout_id):
    local_checkout = _local_checkout(request, checkout_id)
    if isinstance(local_checkout, JsonResponse):
        return local_checkout
    try:
        payload = _json_body(request)
        gateway = payload["gateway"]
        amount = payload["amount"]
        if not gateway or amount is None:
            raise ValueError("gateway and amount are required")
        current = SaleorClient(request.tenant.saleor_mapping).checkout(
            local_checkout.saleor_checkout_id
        )
        gateways = {item["id"] for item in current.get("availablePaymentGateways", [])}
        if gateway not in gateways:
            raise ValueError("gateway is not available for this checkout")
        expected = current["totalPrice"]["gross"]["amount"]
        try:
            amount_value = Decimal(str(amount))
            expected_value = Decimal(str(expected))
        except InvalidOperation as exc:
            raise ValueError("amount must be numeric") from exc
        if amount_value != expected_value:
            raise ValueError("amount must match the current checkout total")
        payment = SaleorClient(request.tenant.saleor_mapping).checkout_payment_create(
            local_checkout.saleor_checkout_id, gateway, amount, payload.get("token", "")
        )
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_payment"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"id": str(local_checkout.id), "payment": payment})


@csrf_exempt
@require_POST
def checkout_complete(request, checkout_id):
    local_checkout = _local_checkout(request, checkout_id)
    if isinstance(local_checkout, JsonResponse):
        return local_checkout
    try:
        payload = _json_body(request) if request.body else {}
        result = SaleorClient(request.tenant.saleor_mapping).checkout_complete(
            local_checkout.saleor_checkout_id, payload.get("payment_data")
        )
        order = result.get("order")
        if order:
            local_checkout.saleor_order_id = order["id"]
            local_checkout.status = order.get("status", "COMPLETED")
            local_checkout.save(update_fields=("saleor_order_id", "status", "updated_at"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_completion"}, status=400)
    except SaleorError as exc:
        return JsonResponse({"error": "saleor_error", "detail": str(exc)}, status=502)
    return JsonResponse({"id": str(local_checkout.id), **result})


@csrf_exempt
@require_POST
def saleor_webhook(request):
    secret = settings.SALEOR_WEBHOOK_SECRET
    signature = request.headers.get("X-Saleor-Signature", "")
    expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest() if secret else ""
    supplied = signature.removeprefix("sha256=")
    if not secret or not hmac.compare_digest(supplied, expected):
        return JsonResponse({"error": "invalid_webhook_signature"}, status=401)
    try:
        payload = json.loads(request.body)
        order = payload.get("order") or payload.get("data", {}).get("order")
        if not order or not order.get("id"):
            return JsonResponse({"status": "ignored"})
        updated = TenantCheckout.objects.filter(saleor_order_id=order["id"]).update(
            status=order.get("status", "UPDATED")
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_webhook"}, status=400)
    return JsonResponse({"status": "processed", "updated": updated})

