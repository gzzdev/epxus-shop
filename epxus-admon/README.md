# epxus-admon

Control plane and tenant-safe commerce gateway for Epxus Shop.

## Responsibilities

- Map an Epxus tenant to a Saleor cell and channel.
- Resolve the tenant on the server from the storefront domain.
- Keep customer identity scoped to an Epxus tenant.
- Expose controlled commerce operations without exposing arbitrary Saleor GraphQL.

The current SQLite database is intentionally limited to the local architecture spike. A
production deployment must use PostgreSQL, a non-default secret key, TLS, authenticated
management endpoints, and a secrets manager for Saleor app tokens.

## Local use

From the repository root:

```bash
docker compose build epxus-admon
docker compose run --rm epxus-admon python manage.py seed_spike
docker compose up -d epxus-admon
```

Provision the mapped channels with a Saleor Local App token having
`MANAGE_CHANNELS`. The token is injected into this process and is not persisted by
`epxus-admon`:

```bash
docker compose exec \
  -e SALEOR_APP_TOKEN='<local-app-token>' \
  epxus-admon python manage.py provision_saleor_channels
```

Local administrator credentials can also be supplied through `SALEOR_ADMIN_EMAIL` and
`SALEOR_ADMIN_PASSWORD`, but an app token is preferred.

After adding `MANAGE_PRODUCTS` to the same app, create an isolated demonstration
catalog for each spike tenant:

```bash
docker compose exec \
  -e SALEOR_APP_TOKEN="$SALEOR_APP_TOKEN" \
  epxus-admon python manage.py provision_spike_catalogs
```

Check tenant resolution:

```bash
curl -H 'Host: norte.localhost' http://127.0.0.1:8100/api/store/context/
curl -H 'Host: sur.localhost' http://127.0.0.1:8100/api/store/context/
```

Customer identity is owned by Epxus and scoped to the resolved tenant:

```text
POST /api/store/customers/register/
POST /api/store/customers/login/
GET  /api/store/customers/me/
```

Registration and login return a signed customer token. Send it as
`Authorization: Bearer <customer-token>` when creating an authenticated checkout.
The same email may exist in different tenants but is unique inside one tenant.

Checkout flow:

```text
POST /api/store/checkouts/
POST /api/store/checkouts/<id>/details/
POST /api/store/checkouts/<id>/shipping/
POST /api/store/checkouts/<id>/payment/
POST /api/store/checkouts/<id>/complete/
```

The details endpoint expects `shipping_address` and `email`; shipping returns the
available methods. Payment expects the configured Saleor `gateway` and the checkout
total as `amount`. A real payment provider must be configured before using the payment
and completion endpoints in production.

Checkout creation returns an access token. Send it on later requests as
`Authorization: Bearer <access-token>` or `X-Epxus-Checkout-Token: <access-token>`.
Retries of checkout creation should include an `Idempotency-Key` header. Saleor order
webhooks are received at `/api/webhooks/saleor/` and require `SALEOR_WEBHOOK_SECRET`.

Authenticated checkouts are linked to the Epxus customer and use the customer's stored
email. Guest checkouts remain supported and are protected by their checkout token.

During local development only, setting `EPXUS_ALLOW_TENANT_HEADER=True` allows
`X-Epxus-Tenant` to select a tenant explicitly. It is disabled by default and must not
be enabled for untrusted public traffic.

## Tests

```bash
docker compose run --rm epxus-admon python manage.py test
```

