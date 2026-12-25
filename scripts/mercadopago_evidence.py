"""The evidence behind the Mercado Pago overlay: what was probed, when, and the answer.

Data only. ``mercadopago_overlay`` imports every name and applies the
corrections; the tables live here so neither file passes 1000 lines.
"""

from __future__ import annotations

from typing import Any

OFFICIAL_SDK_VERSION: str = "3.5.0"
"""The release of ``mercadopago`` (PyPI) :data:`OFFICIAL_SDK_CALLS` was read from.

``make mercadopago-diff`` reads the current release and reports the
difference, so a newer SDK shows up as work to do rather than as silence.
"""

OFFICIAL_SDK_CALLS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/authorized_payments/search"),
        ("GET", "/authorized_payments/{}"),
        ("POST", "/checkout/preferences"),
        ("GET", "/checkout/preferences/search"),
        ("GET", "/checkout/preferences/{}"),
        ("PUT", "/checkout/preferences/{}"),
        ("POST", "/merchant_orders"),
        ("GET", "/merchant_orders/search"),
        ("GET", "/merchant_orders/{}"),
        ("PUT", "/merchant_orders/{}"),
        ("POST", "/oauth/token"),
        ("GET", "/point/integration-api/devices"),
        ("POST", "/point/integration-api/devices/{}/payment-intents"),
        ("DELETE", "/point/integration-api/devices/{}/payment-intents/{}"),
        ("GET", "/point/integration-api/payment-intents/{}"),
        ("POST", "/preapproval"),
        ("GET", "/preapproval/search"),
        ("GET", "/preapproval/{}"),
        ("PUT", "/preapproval/{}"),
        ("POST", "/preapproval_plan"),
        ("GET", "/preapproval_plan/search"),
        ("GET", "/preapproval_plan/{}"),
        ("PUT", "/preapproval_plan/{}"),
        ("GET", "/users/me"),
        ("POST", "/v1/advanced_payments"),
        ("GET", "/v1/advanced_payments/search"),
        ("GET", "/v1/advanced_payments/{}"),
        ("PUT", "/v1/advanced_payments/{}"),
        ("POST", "/v1/advanced_payments/{}/disbursements/{}/refunds"),
        ("POST", "/v1/advanced_payments/{}/disburses"),
        ("GET", "/v1/advanced_payments/{}/refunds"),
        ("POST", "/v1/advanced_payments/{}/refunds"),
        ("POST", "/v1/card_tokens"),
        ("GET", "/v1/card_tokens/{}"),
        ("GET", "/v1/chargebacks/search"),
        ("GET", "/v1/chargebacks/{}"),
        ("POST", "/v1/customers"),
        ("GET", "/v1/customers/search"),
        ("DELETE", "/v1/customers/{}"),
        ("GET", "/v1/customers/{}"),
        ("PUT", "/v1/customers/{}"),
        ("GET", "/v1/customers/{}/cards"),
        ("POST", "/v1/customers/{}/cards"),
        ("DELETE", "/v1/customers/{}/cards/{}"),
        ("GET", "/v1/customers/{}/cards/{}"),
        ("PUT", "/v1/customers/{}/cards/{}"),
        ("GET", "/v1/identification_types"),
        ("GET", "/v1/orders"),
        ("POST", "/v1/orders"),
        ("GET", "/v1/orders/{}"),
        ("POST", "/v1/orders/{}/cancel"),
        ("POST", "/v1/orders/{}/capture"),
        ("POST", "/v1/orders/{}/process"),
        ("POST", "/v1/orders/{}/refund"),
        ("POST", "/v1/orders/{}/transactions"),
        ("DELETE", "/v1/orders/{}/transactions/{}"),
        ("PUT", "/v1/orders/{}/transactions/{}"),
        ("GET", "/v1/payment_methods"),
        ("POST", "/v1/payments"),
        ("GET", "/v1/payments/search"),
        ("GET", "/v1/payments/{}"),
        ("PUT", "/v1/payments/{}"),
        ("GET", "/v1/payments/{}/refunds"),
        ("POST", "/v1/payments/{}/refunds"),
        ("GET", "/v1/payments/{}/refunds/{}"),
    }
)
"""Every ``(METHOD, path)`` the provider's SDK calls, path params as ``{}``.

Pinned so the authority can be checked offline: a test asserts the
generated document covers every entry. Refresh it with
``make mercadopago-diff``, which reads the SDK from PyPI.

Resolved with ``ast``, including URLs the SDK builds through a local
variable — ``disbursement_refund.py`` builds three that way, and reading
only literal arguments hid two real operations on the first pass.
"""


_VERBS: frozenset[str] = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options"}
)
"""Keys under a path item that denote an operation, not metadata."""

_FREE_OBJECT: dict[str, Any] = {"type": "object", "additionalProperties": True}
"""A body or response nobody here has observed, rendered ``dict[str, Any]``."""


SDK_COVERAGE_URL: str = (
    "https://raw.githubusercontent.com/mercadopago/openapi/main/spec3.sdk.yaml"
)
"""The provider's second spec variant, annotated per operation.

``spec3.yaml`` — the document :mod:`regen_mercado_pago` vendors — carries no
statement about which official SDK implements what. ``spec3.sdk.yaml`` does,
as ``x-mp-sdk-coverage`` on every operation::

    x-mp-sdk-coverage: ['php', 'nodejs', 'java', 'python', 'ruby', 'dotnet', 'go']

That is machine-readable, from the provider, about the exact question
:data:`OFFICIAL_SDK_CALLS` answers by hand.
"""

SDK_COVERAGE_DATE: str = "2026-09-05"
"""When the cross-check below was measured."""

SDK_COVERAGE_TOTALS: dict[str, int] = {
    "annotated": 142,
    "python": 44,
    "ours": 65,
    "agreeing": 39,
}
"""What the two inventories look like side by side, on :data:`SDK_COVERAGE_DATE`.

All 142 operations in the document are annotated, 44 of them list
``python``; :data:`OFFICIAL_SDK_CALLS` holds 65 call sites read from the
sdist; 39 appear in both.
"""

SDK_COVERAGE_DISAGREEMENTS: dict[tuple[str, str], str] = {
    ("DELETE", "/v1/customers/{}/delete"): "no such call in mercadopago 3.5.0",
    ("GET", "/preapproval/export"): "no such call in mercadopago 3.5.0",
    ("GET", "/v1/payment_methods/installments"): "no such call in mercadopago 3.5.0",
    ("PUT", "/v1/chargebacks/{}"): "chargeback.py calls only search and get",
    ("PUT", "/v1/payments/{}/cancellations"): "no such call in mercadopago 3.5.0",
}
"""Operations the annotation claims for python that the python SDK does not call.

**This is why the annotation is a third opinion, not a replacement.** The
tempting reading of ``x-mp-sdk-coverage`` is that it retires the hand-read
:data:`OFFICIAL_SDK_CALLS`. Measured on :data:`SDK_COVERAGE_DATE` against
``mercadopago`` :data:`OFFICIAL_SDK_VERSION` — which is also the latest
release on PyPI, so this is not a stale-pin artefact — five of the 44
operations it marks ``python`` have no call site in the SDK's source at
all::

    $ grep -rn 'chargebacks' mercadopago-3.5.0/mercadopago/resources/*.py
    chargeback.py:30:  self._get(uri="/v1/chargebacks/search", ...)
    chargeback.py:43:  self._get(uri="/v1/chargebacks/" + self._path_param(...))

No ``PUT``. The other four spell nothing in the package.

So the annotation is evidence about **the provider's intent**, and the
sdist is evidence about **the code that ships**. Where they disagree the
code wins, for the same reason the SDK beats ``spec3.yaml`` elsewhere in
this module: an integration runs against what is implemented.

``make mercadopago-diff`` re-measures this and reports any entry that has
since appeared or disappeared, so a provider correction shows up as drift
rather than as silence.
"""


PROBE_DATE: str = "2026-08-28"
"""When :data:`PROBED_OPERATIONS` was observed."""

PROBED_OPERATIONS: dict[tuple[str, str], int] = {
    ("GET", "/authorized_payments/search"): 401,
    ("GET", "/authorized_payments/{}"): 401,
    ("GET", "/checkout/preferences/search"): 200,
    ("GET", "/checkout/preferences/{}"): 400,
    ("GET", "/instore/qr/seller/collectors/{}/pos/{}/orders"): 403,
    ("GET", "/merchant_orders/search"): 401,
    ("GET", "/merchant_orders/{}"): 401,
    ("GET", "/point/integration-api/devices"): 403,
    ("GET", "/point/integration-api/payment-intents/{}"): 403,
    ("GET", "/preapproval/search"): 401,
    ("GET", "/preapproval/{}"): 401,
    ("GET", "/preapproval_plan/search"): 401,
    ("GET", "/preapproval_plan/{}"): 401,
    ("GET", "/users/me"): 403,
    ("GET", "/v1/advanced_payments/search"): 401,
    ("GET", "/v1/advanced_payments/{}"): 401,
    ("GET", "/v1/advanced_payments/{}/refunds"): 401,
    ("GET", "/v1/card_tokens/{}"): 401,
    ("GET", "/v1/chargebacks/search"): 400,
    ("GET", "/v1/chargebacks/{}"): 400,
    ("GET", "/v1/customers/search"): 401,
    ("GET", "/v1/customers/{}"): 401,
    ("GET", "/v1/customers/{}/cards"): 401,
    ("GET", "/v1/customers/{}/cards/{}"): 401,
    ("GET", "/v1/identification_types"): 400,
    ("GET", "/v1/orders"): 403,
    ("GET", "/v1/orders/{}"): 403,
    ("GET", "/v1/payment_methods"): 401,
    ("GET", "/v1/payments/search"): 401,
    ("GET", "/v1/payments/{}"): 401,
    ("GET", "/v1/payments/{}/refunds"): 401,
    ("GET", "/v1/payments/{}/refunds/{}"): 401,
}
"""Status each operation answered to an unauthenticated request.

`401`, `403` and `400` mean the route exists and the auth or parameter gate
replied first. `404` would mean it is not routed — none remain, since the
three that answered it were removed.

**Only `GET` appears here, and that is not an oversight.** The probe is per
method *and* path, so it speaks for the verb it uses and no other: measured
:data:`PROBE_DATE`, ``GET /v1/customers`` answers `404` while
``POST /v1/customers`` is the endpoint the provider's SDK creates customers
with. The non-``GET`` operations were probed later, in the sandbox, with
requests built not to succeed — :data:`SANDBOX_ROUTED_OPERATIONS` and
:data:`UNROUTED_OPERATIONS`.

**Every entry left here is also called by the provider's SDK**, which is
what vouches for it; the status is kept as a secondary record. The sandbox
probe of :data:`SANDBOX_PROBE_DATE` showed that on several prefixes
``401``/``403`` comes before routing, so a status alone does not prove a
route. The 34 entries this probe was the only evidence for were re-measured
on :data:`SELLER_PROBE_DATE` against an invented sibling and moved out
(``vendor/mercadopago-evidence.md`` section 9.8): 20 to
:data:`SELLER_ROUTED_GETS`, 2 to :data:`UNROUTED_OPERATIONS`, and 12 now
carry :data:`UNVERIFIED_NOTE`.
"""

SELLER_PROBE_DATE: str = "2026-10-10"
"""When :data:`SELLER_ROUTED_GETS` was observed."""

SELLER_ROUTED_GETS: dict[tuple[str, str], str] = {
    ("GET", "/terminals/v1/actions/{}"): (
        "404 `order_not_found`; an invented sibling answers the edge's generic 404"
    ),
    ("GET", "/terminals/v1/list"): (
        "200 with a `terminals` / `paging` envelope; an invented sibling answers 404"
    ),
    ("GET", "/point/integration-api/refund/{}"): (
        "400 'Intent ID is not valid'; an invented sibling answers 404 'Action "
        "not supported'"
    ),
    ("GET", "/pos"): ("200 with a paging envelope; an invented sibling answers 404"),
    ("GET", "/pos/{}"): (
        "404 `pos_does_not_exist`; an invented sibling answers the edge's generic 404"
    ),
    ("GET", "/post-purchase/v1/claims/search"): (
        "403 from the PolicyAgent; an invented sibling answers 404"
    ),
    ("GET", "/post-purchase/v1/claims/{}"): (
        "403 from the PolicyAgent; an invented sibling answers 404"
    ),
    ("GET", "/preapproval/export"): (
        "200 with a ZIP body; an invented sibling answers 404"
    ),
    ("GET", "/users/{}/stores/search"): (
        "200 with a paging envelope for the token's own user; an invented "
        "sibling answers the proxy's HTML 403"
    ),
    ("GET", "/v1/account/release_report/config"): (
        "404 `config_not_found_for_user`; an invented sibling answers 'Resource"
        " … not found.'"
    ),
    ("GET", "/v1/account/release_report/list"): (
        "200 `[]`; an invented sibling answers 404"
    ),
    ("GET", "/v1/account/release_report/search"): (
        "200 with a paging envelope; an invented sibling answers 404"
    ),
    ("GET", "/v1/account/release_report/task/{}"): (
        "403 `internal_error` for a numeric id; a non-numeric one answers 400 "
        "'Failed to convert taskId', naming the route's parameter"
    ),
    ("GET", "/v1/account/settlement_report/config"): (
        "`config_not_found_for_user`; an invented sibling answers an empty 404"
    ),
    ("GET", "/v1/account/settlement_report/list"): (
        "200 `[]`; an invented sibling answers an empty 404"
    ),
    ("GET", "/v1/account/settlement_report/search"): (
        "200 with a paging envelope; an invented sibling answers an empty 404"
    ),
    ("GET", "/v1/account/settlement_report/task/{}"): (
        "400 `internal_error` for a numeric id; a non-numeric one answers a 400"
        " with empty fields"
    ),
    ("GET", "/v1/customers/{}/addresses"): (
        "401 'access denied'; an invented sibling answers 404 'Resource … not found.'"
    ),
    ("GET", "/v1/payment_methods/installments"): (
        "400 'the payment_method_id or bin are required'; an invented sibling "
        "answers 404"
    ),
    ("GET", "/v2/wallet_connect/agreements/{}"): (
        "403 from the PolicyAgent for a numeric id; an invented sibling answers 404"
    ),
}
"""``GET`` operations told apart from an invented sibling, with what each answered.

Measured on :data:`SELLER_PROBE_DATE` with a test seller's production token
(the credential that charges in the sandbox), ``GET`` only, an id of
``999999999999`` (the token's own user id under ``/users/{id}``). The sibling
replaces the last segment with ``tempest-unrouted``. Where that last segment
is itself a parameter the sibling matches the same template, so only an
answer that names the domain (``pos_does_not_exist``, ``order_not_found``)
or the parameter counts — a generic "not found" from both does not, and
those operations stayed unverified.
"""

UNVERIFIED_NOTE: str = (
    "\n\n**Unverified.** Neither the provider's SDK nor an unauthenticated "
    "probe covers this operation, so nothing here confirms the API routes it."
)
"""Appended to the description of an operation no source vouches for.

The generator renders an operation's description into the generated method's
docstring, so this reaches the consumer reading the client — which is the
point. Without it, an operation backed by the provider's own SDK and one
backed by the document alone look identical.
"""

SANDBOX_PROBE_DATE: str = "2026-10-09"
"""When :data:`SANDBOX_ROUTED_OPERATIONS` and ``AuthenticatedUser`` were observed."""

SANDBOX_ROUTED_OPERATIONS: dict[tuple[str, str], str] = {
    ("PUT", "/checkout/preferences/{}/expire"): (
        "with the sandbox token, 404 'The preference with identifier ... was "
        "not found'; a made-up sibling answers the generic 'resource ... not "
        "found'"
    ),
    ("POST", "/v2/wallet_connect/agreements"): "403 unauthenticated; sibling 404",
    ("DELETE", "/v2/wallet_connect/agreements/{}"): (
        "403 unauthenticated; sibling 404"
    ),
    ("POST", "/v2/wallet_connect/agreements/{}/payer_token"): (
        "403 unauthenticated; sibling 404"
    ),
    ("POST", "/v2/wallet_connect/discounts"): "403 unauthenticated; sibling 404",
    ("POST", "/v2/wallet_connect/coupons"): "403 unauthenticated; sibling 404",
    ("POST", "/v1/payouts"): "400 'Invalid site' unauthenticated; sibling 404",
    ("PUT", "/v1/payouts/{}/transactions/{}/cancel"): (
        "400 'Invalid site' unauthenticated; sibling 404"
    ),
    ("POST", "/v1/transaction-intents/process"): (
        "400 'Invalid site' unauthenticated; sibling 405"
    ),
    ("DELETE", "/instore/qr/seller/collectors/{}/pos/{}/orders"): (
        "with the sandbox token, 400 'pos_obtainment_by_external_id_error'; sibling 404"
    ),
    ("PUT", "/instore/qr/seller/collectors/{}/stores/{}/pos/{}/orders"): (
        "with the sandbox token, 400 'Collector ID and Caller ID must be the "
        "same'; sibling 404"
    ),
    ("POST", "/instore/orders/{}/confirmation"): "403 unauthenticated; sibling 404",
    ("POST", "/instore/orders/qr/seller/collectors/{}/pos/{}/qrs"): (
        "403 unauthenticated; sibling 404"
    ),
    ("PUT", "/instore/orders/qr/seller/collectors/{}/pos/{}/qrs"): (
        "403 unauthenticated; sibling 404"
    ),
    ("DELETE", "/mpmobile/instore/qr/{}/{}"): (
        "403 unauthenticated, 403 'Forbidden' from the service with the "
        "sandbox token; sibling 404 'Route not found'"
    ),
    ("POST", "/users/{}/stores"): (
        "400 'Malformed Json' unauthenticated; sibling 403 from the edge proxy"
    ),
    ("PUT", "/users/{}/stores/{}"): (
        "404 'store_not_found' unauthenticated; sibling 403 from the edge proxy"
    ),
    ("DELETE", "/users/{}/stores/{}"): (
        "404 'store_not_found' unauthenticated; sibling 403 from the edge proxy"
    ),
    ("POST", "/pos"): "403 unauthenticated; sibling 404",
    ("PUT", "/pos/{}"): "403 unauthenticated; sibling 404",
    ("DELETE", "/pos/{}"): "403 unauthenticated; sibling 404",
    ("POST", "/v1/customers/{}/addresses"): (
        "401 unauthenticated; sibling 404 from the customers service"
    ),
    ("PUT", "/v1/customers/{}/addresses/{}"): (
        "401 unauthenticated; sibling 404 from the customers service"
    ),
    ("DELETE", "/v1/customers/{}/addresses/{}"): (
        "401 unauthenticated; sibling 404 from the customers service"
    ),
    ("POST", "/v1/account/release_report/config"): (
        "with the sandbox token, 400; sibling 404 'Resource ... not found'"
    ),
    ("PUT", "/v1/account/release_report/config"): (
        "with the sandbox token, 400; sibling 404 'Resource ... not found'"
    ),
    ("POST", "/v1/account/release_report"): (
        "with the sandbox token, 400; sibling 404 'Resource ... not found'"
    ),
    ("POST", "/v1/account/release_report/schedule"): (
        "with the sandbox token, 400; sibling 404 'Resource ... not found'"
    ),
    ("POST", "/v1/account/settlement_report/config"): (
        "with the sandbox token, 400 'Error binding request'; sibling 404"
    ),
    ("PUT", "/v1/account/settlement_report/config"): (
        "with the sandbox token, 400 'Error binding request'; sibling 404"
    ),
    ("POST", "/v1/account/settlement_report"): (
        "with the sandbox token, 400; sibling 404 'Resource ... not found'"
    ),
    ("POST", "/v1/account/settlement_report/schedule"): (
        "with the sandbox token, 404 'Configuration not found. Please create "
        "a configuration first.'; sibling 404 'Resource ... not found'"
    ),
}
"""Non-``GET`` operations the sandbox showed are routed, and how.

Measured :data:`SANDBOX_PROBE_DATE` with requests that cannot succeed:
every body was malformed JSON (``{``) and every path id was
``999999999999``, sent once without credentials and once with a sandbox
(``TEST-``) token. Each entry is recorded only when its answer differs from
a made-up path under the same prefix (the *sibling*) — a status alone does
not count, because some prefixes answer ``401``/``403`` before routing.

Eleven of the 47 operations nothing vouched for are not here: their answer
matched the sibling's (``/terminals/v1``, ``/post-purchase/v1/claims/{id}``,
two ``/point/integration-api`` refunds), or the only safe probe was the
unauthenticated one and it matched too (the two ``DELETE .../schedule``,
which with a token would switch a real schedule off). Those keep
:data:`UNVERIFIED_NOTE`. Four more answered as unrouted and are in
:data:`UNROUTED_OPERATIONS`.

"Routed" here is an inference from a difference, and the strength of the
difference varies by entry. An answer from the service itself (a body
naming the resource, a binding error) is strong. A bare ``403`` where the
sibling gets ``404`` shows the gateway treats the path differently from a
made-up one, which is what a configured route looks like — but it is not
the service answering. Each entry's text says which kind it is.
"""

CHARGEBACK_PROBE_DATE: str = "2026-10-10"
"""When ``GET /v1/chargebacks/search`` was observed with a test seller's token."""

OBSERVED_SCHEMAS: dict[str, dict[str, Any]] = {
    "ChargebackSearchPaging": {
        "type": "object",
        "properties": {
            "offset": {"type": "integer"},
            "limit": {"type": "integer"},
            "total": {"type": "integer"},
        },
    },
    "ChargebackSearchResponse": {
        "type": "object",
        "properties": {
            "paging": {"$ref": "#/components/schemas/ChargebackSearchPaging"},
            "results": {
                "type": "array",
                "items": {"type": "object", "additionalProperties": True},
            },
        },
    },
    "AuthenticatedUserIdentification": {
        "type": "object",
        "properties": {
            "type": {"type": "string"},
            "number": {"type": "string"},
        },
    },
    "AuthenticatedUserPhone": {
        "type": "object",
        "properties": {
            "area_code": {"type": "string"},
            "number": {"type": "string"},
            "extension": {"type": "string"},
            "verified": {"type": "boolean"},
        },
    },
    "AuthenticatedUserThumbnail": {
        "type": "object",
        "properties": {
            "picture_id": {"type": "string"},
            "picture_url": {"type": "string"},
        },
    },
    "AuthenticatedUserCompany": {
        "type": "object",
        "properties": {
            "brand_name": {"type": "string"},
            "corporate_name": {"type": "string"},
            "identification": {"type": "string"},
            "soft_descriptor": {"type": "string"},
            "city_tax_id": {"type": "string"},
            "state_tax_id": {"type": "string"},
            "cust_type_id": {"type": "string"},
        },
    },
    "AuthenticatedUser": {
        "type": "object",
        "description": (
            "The account an access token belongs to. Every field was present "
            f"in the response observed on {SANDBOX_PROBE_DATE}; none is "
            "declared required, because one observation cannot say which "
            "the provider always sends. Fields observed only as `null`, and "
            "the nested reputation and status blocks, are not declared and "
            "are kept as extra fields."
        ),
        "properties": {
            "id": {"type": "integer"},
            "nickname": {"type": "string"},
            "registration_date": {"type": "string", "format": "date-time"},
            "first_name": {"type": "string"},
            "last_name": {"type": "string"},
            "country_id": {"type": "string"},
            "site_id": {"type": "string"},
            "email": {"type": "string"},
            "secure_email": {"type": "string"},
            "user_type": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "points": {"type": "integer"},
            "permalink": {"type": "string"},
            "seller_experience": {"type": "string"},
            "identification": {
                "$ref": "#/components/schemas/AuthenticatedUserIdentification"
            },
            "phone": {"$ref": "#/components/schemas/AuthenticatedUserPhone"},
            "thumbnail": {"$ref": "#/components/schemas/AuthenticatedUserThumbnail"},
            "company": {"$ref": "#/components/schemas/AuthenticatedUserCompany"},
        },
    },
}
"""Schemas read off responses the sandbox returned on :data:`SANDBOX_PROBE_DATE`.

Each field is one that appeared with a non-null value; its type is the JSON
type observed. The redacted payloads they were read from are the fixtures
under ``tests/integrations/payment/mercado_pago/fixtures/``, and a test
validates each fixture against the generated model, so a schema here that
stops matching its observation fails offline.
"""

LIFTED_ENUMS: dict[str, dict[str, str]] = {
    "Order": {"status": "OrderStatus", "status_detail": "OrderStatusDetail"},
    "OrderTransactionPayment": {
        "status": "OrderTransactionPaymentStatus",
        "status_detail": "OrderTransactionPaymentStatusDetail",
    },
}
"""Order response states the document lists and the API does not stay within.

Measured on :data:`SANDBOX_PROBE_DATE` (``vendor/mercadopago-evidence.md``
section 9), every value outside the declared ``enum``:

* ``Order.status``: ``failed`` (a declined card), ``refunded``;
* ``Order.status_detail``: ``canceled``, ``failed``, ``partially_refunded``,
  ``refunded``;
* ``OrderTransactionPayment.status``: ``canceled``, ``failed``,
  ``refunded``;
* ``OrderTransactionPayment.status_detail``: ``waiting_transfer``,
  ``canceled_transaction``, ``rejected_by_issuer``, ``refunded``.

Before this lift, ``Order.model_validate`` refused the answer to **creating
a Pix** (``waiting_transfer`` on the payment), and the reads of a cancelled,
refunded or declined order — so ``create_order`` raised after the order
existed. The same correction as OpenPix's ``Charge.status``
(:func:`overlay_enums.lift_enum`): the declared values become a component of
their own, so the generated enum class keeps its name, and the property
accepts any string.
"""

PROVIDER_DEPRECATED_SDK_CALLS: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/v1/payments"),
        ("GET", "/v1/payments/search"),
        ("GET", "/v1/payments/{}"),
        ("PUT", "/v1/payments/{}"),
        ("GET", "/v1/payments/{}/refunds"),
        ("POST", "/v1/payments/{}/refunds"),
        ("GET", "/v1/payments/{}/refunds/{}"),
    }
)
"""Calls :data:`OFFICIAL_SDK_CALLS` makes that this package no longer models.

Every one belongs to the Payments API, removed by
:data:`DEPRECATED_OPERATIONS`. The official SDK still ships them; the
provider's dashboard says the API is going away. A test pins that the
operations the SDK calls and we do not model are exactly these, so any
other gap still fails.
"""
