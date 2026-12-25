"""What this repo corrects in the vendored Mercado Pago specification.

``vendor/mercadopago-openapi.yaml`` **does** have an upstream —
``spec3.yaml`` in ``github.com/mercadopago/openapi``, refreshed by ``make
mercadopago-fetch`` (see ``vendor/PROVENANCE.md``). What a refresh cannot do
is retire a correction here on its own: measured 2026-08-30, the provider's
document omits seven operations the provider's own SDK calls, and carries
three that answer ``404``.

**The provider's own Python SDK is the authority instead.** ``mercadopago``
on PyPI is written by Mercado Pago and names the URL of every operation it
calls, so where our document and that SDK disagree, the SDK wins — that is
the rule this module enforces, one named correction at a time.

The rule is *authority on conflict*, not a ceiling on the surface. The SDK
is a thin wrapper over the resources most integrations use; our document
carries 85 operations it never touches — settlement and release reports,
post-purchase claims, in-store QR, terminals, wallet connect, stores and
POS — and probing them answers ``401``/``403``, not ``404``. Silence from
the SDK is not denial, so those stay unless the provider is retiring them.

Five kinds of correction, in the order :func:`apply` runs them:

* **Paths the API does not route**, where the SDK spells the same operation
  differently. The SDK's spelling wins.
* **Operations the document declares and the API does not route**, with no
  counterpart in the SDK to correct them towards. Removed — or, for the
  ones the sandbox answered as unrouted (:data:`UNROUTED_OPERATIONS`), kept
  and marked in their docstring, since removing a public method is a
  separate decision.
* **Operations the provider is retiring** (:data:`DEPRECATED_OPERATIONS`).
  Removed, with the schemas only they reached.
* **Response enums** (:data:`LIFTED_ENUMS`), moved to a component of their
  own so a new value does not refuse the whole read.
* **Operations the SDK calls and the document omits.** Added with the SDK's
  own path and verb. A body or response is typed only where it was
  observed against the sandbox (:data:`OBSERVED_SCHEMAS`); the rest stay
  ``dict[str, Any]``, because a shape nobody measured is worse than no
  shape.

Nothing else. An endpoint neither source knows about is not invented here —
that is the defect ``tempest-fastapi-sdk`` 0.259.0 shipped on OpenPix and
0.260.0 removed.

## How a missing route is told from a guarded one

An unauthenticated request to ``api.mercadopago.com`` answers ``401``,
``403`` or ``400`` when the route exists and the auth or parameter gate
replies first, and ``404`` when it is not routed.

**That probe is per method *and* path, so it only validates the verb it
uses.** Measured 2026-08-28: ``GET /v1/customers`` answers ``404`` while
``POST /v1/customers`` is the endpoint the SDK creates customers with. A
``GET`` probe therefore says nothing about a ``DELETE`` operation, and the
customer correction rests on the SDK alone.

**And a status that is not ``404`` is not proof by itself.** Measured
:data:`SANDBOX_PROBE_DATE`: on several prefixes a policy gate answers
before routing — ``POST /terminals/v1/<anything>`` answers ``401`` and
``POST /post-purchase/v1/claims/<id>/<anything>`` answers ``403``, for
paths that do not exist. :data:`SANDBOX_ROUTED_OPERATIONS` therefore
records an operation only when its answer differs from a made-up path
under the same prefix, and says how.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

from mercadopago_evidence import (
    _FREE_OBJECT as _FREE_OBJECT,
)
from mercadopago_evidence import (
    _VERBS as _VERBS,
)
from mercadopago_evidence import (
    CHARGEBACK_PROBE_DATE as CHARGEBACK_PROBE_DATE,
)
from mercadopago_evidence import (
    LIFTED_ENUMS as LIFTED_ENUMS,
)
from mercadopago_evidence import (
    OBSERVED_SCHEMAS as OBSERVED_SCHEMAS,
)
from mercadopago_evidence import (
    OFFICIAL_SDK_CALLS as OFFICIAL_SDK_CALLS,
)
from mercadopago_evidence import (
    OFFICIAL_SDK_VERSION as OFFICIAL_SDK_VERSION,
)
from mercadopago_evidence import (
    PROBE_DATE as PROBE_DATE,
)
from mercadopago_evidence import (
    PROBED_OPERATIONS as PROBED_OPERATIONS,
)
from mercadopago_evidence import (
    PROVIDER_DEPRECATED_SDK_CALLS as PROVIDER_DEPRECATED_SDK_CALLS,
)
from mercadopago_evidence import (
    SANDBOX_PROBE_DATE as SANDBOX_PROBE_DATE,
)
from mercadopago_evidence import (
    SANDBOX_ROUTED_OPERATIONS as SANDBOX_ROUTED_OPERATIONS,
)
from mercadopago_evidence import (
    SDK_COVERAGE_DATE as SDK_COVERAGE_DATE,
)
from mercadopago_evidence import (
    SDK_COVERAGE_DISAGREEMENTS as SDK_COVERAGE_DISAGREEMENTS,
)
from mercadopago_evidence import (
    SDK_COVERAGE_TOTALS as SDK_COVERAGE_TOTALS,
)
from mercadopago_evidence import (
    SDK_COVERAGE_URL as SDK_COVERAGE_URL,
)
from mercadopago_evidence import (
    SELLER_PROBE_DATE as SELLER_PROBE_DATE,
)
from mercadopago_evidence import (
    SELLER_ROUTED_GETS as SELLER_ROUTED_GETS,
)
from mercadopago_evidence import (
    UNVERIFIED_NOTE as UNVERIFIED_NOTE,
)
from overlay_enums import lift_enum


@dataclass(frozen=True)
class PathCorrection:
    """One operation the vendored document routes to the wrong path.

    Attributes:
        method (str): The HTTP verb, lower case.
        wrong (str): The path template as vendored.
        right (str): The path template the SDK calls.
        evidence (str): Why the SDK's spelling wins, in one line.
    """

    method: str
    wrong: str
    right: str
    evidence: str


@dataclass(frozen=True)
class DeadOperation:
    """One operation the document declares and the API does not route.

    Attributes:
        method (str): The HTTP verb, lower case.
        path (str): The path template to drop.
        evidence (str): The measurement, and why no correction replaces it.
    """

    method: str
    path: str
    evidence: str


@dataclass(frozen=True)
class AddedOperation:
    """One operation the SDK calls and the document omits.

    Attributes:
        method (str): The HTTP verb, lower case.
        path (str): The path template, in this document's parameter names.
        operation_id (str): Drives the generated method name.
        summary (str): One line, as the generator renders it.
        description (str): What it does, and what is not modelled.
        source (str): The SDK module and method that calls it.
        query (tuple[str, ...]): Optional integer query parameters to declare.
        required_query (tuple[str, ...]): Required string query parameters
            to declare, for a filter the provider refuses the call without.
        has_body (bool): Whether the operation takes a request body.
        response_schema (str | None): Name of the :data:`OBSERVED_SCHEMAS`
            entry the ``200`` response renders as, or ``None`` when the
            response was never observed and stays ``dict[str, Any]``.
        observed_on (str): When that response was observed.
    """

    method: str
    path: str
    operation_id: str
    summary: str
    description: str
    source: str
    query: tuple[str, ...] = ()
    required_query: tuple[str, ...] = ()
    has_body: bool = False
    response_schema: str | None = None
    observed_on: str = SANDBOX_PROBE_DATE


PATH_CORRECTIONS: tuple[PathCorrection, ...] = (
    PathCorrection(
        method="delete",
        wrong="/v1/customers/{id}/delete",
        right="/v1/customers/{id}",
        evidence=(
            "mercadopago 3.5.0 resources/customer.py:delete calls "
            "DELETE /v1/customers/<id>. The SDK is the only evidence here: "
            "an unauthenticated GET probe cannot speak for a DELETE "
            "operation, since 404 is returned per method and path"
        ),
    ),
    PathCorrection(
        method="get",
        wrong="/authorized_payments",
        right="/authorized_payments/search",
        evidence=(
            "the operation is a search — its parameters are preapproval_id, "
            "status, limit, offset — and mercadopago 3.5.0 "
            "resources/authorized_payment.py:search calls "
            "GET /authorized_payments/search; measured 2026-08-28, that GET "
            "answers 401 and GET /authorized_payments answers 404"
        ),
    ),
)
"""Operations whose path the SDK spells differently, and correctly."""

DEAD_OPERATIONS: tuple[DeadOperation, ...] = (
    DeadOperation(
        method="get",
        path="/instore/integrator",
        evidence=(
            "measured 2026-08-28, GET /instore/integrator answers 404 while "
            "every other /instore path in this document answers 401 or 403. "
            "The SDK does not cover it, so there is no second source to "
            "correct it towards. The PATCH on the same path stays: 404 is "
            "per method, and no probe speaks for it"
        ),
    ),
    DeadOperation(
        method="get",
        path="/stores/{id}",
        evidence=(
            "measured 2026-08-28, GET /stores/123 answers 404 while "
            "GET /users/123/stores/search answers 403. Turning one into the "
            "other would be a guess, so the operation is dropped rather "
            "than moved"
        ),
    ),
    DeadOperation(
        method="get",
        path="/post-purchase/v1/claims/reasons/{reason_id}",
        evidence=(
            "measured 2026-08-28, it answers 404 while every other "
            "/post-purchase path in this document answers 403"
        ),
    ),
)
"""Operations removed because the API does not route them."""

DEPRECATED_OPERATIONS: tuple[DeadOperation, ...] = (
    DeadOperation(
        method="post",
        path="/v1/payments",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="get",
        path="/v1/payments/search",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="get",
        path="/v1/payments/{id}",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="put",
        path="/v1/payments/{id}",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="put",
        path="/v1/payments/{id}/cancellations",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="get",
        path="/v1/payments/{id}/refunds",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="post",
        path="/v1/payments/{id}/refunds",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="get",
        path="/v1/payments/{id}/refunds/{refund_id}",
        evidence=(
            f"the provider's dashboard labels the Payments API \"Esta API será "
            f'descontinuada em breve" (observed {SANDBOX_PROBE_DATE}); the '
            "Orders API (/v1/orders) replaces it, measured end to end in the "
            "sandbox — vendor/mercadopago-evidence.md section 9"
        ),
    ),
    DeadOperation(
        method="get",
        path=("/instore/qr/seller/collectors/{user_id}/pos/{external_pos_id}/orders"),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
    DeadOperation(
        method="delete",
        path=("/instore/qr/seller/collectors/{user_id}/pos/{external_pos_id}/orders"),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
    DeadOperation(
        method="put",
        path=("/mpmobile/instore/qr/{user_id}/{external_id}"),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
    DeadOperation(
        method="delete",
        path=("/mpmobile/instore/qr/{user_id}/{external_id}"),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
    DeadOperation(
        method="put",
        path=(
            "/instore/qr/seller/collectors/{user_id}/stores/{external_store_id}/pos/{external_pos_id}/orders"
        ),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
    DeadOperation(
        method="post",
        path=(
            "/instore/orders/qr/seller/collectors/{user_id}/pos/{external_pos_id}/qrs"
        ),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
    DeadOperation(
        method="put",
        path=(
            "/instore/orders/qr/seller/collectors/{user_id}/pos/{external_pos_id}/qrs"
        ),
        evidence="the vendored specification itself marks it deprecated: true",
    ),
)
"""Operations removed because the provider is retiring them.

Two sources, both from the provider. The Payments API (``/v1/payments``
and its refunds) is labelled *"Esta API será descontinuada em breve"* on
the dashboard where an integration picks its API type, and the Orders API
that replaces it was exercised end to end in the sandbox — Pix and card,
create, read, capture, cancel, partial and full refund. The in-store QR
operations are the ones the vendored specification itself marks
``deprecated: true``.

Removed rather than marked: a deprecated route kept in the client is a
route a new integration builds on. The provider's own Python SDK still
calls the Payments API, which is why :data:`PROVIDER_DEPRECATED_SDK_CALLS`
exempts those calls from the "the SDK is the authority" rule instead of
quietly failing it.
"""

UNROUTED_OPERATIONS: tuple[DeadOperation, ...] = (
    DeadOperation(
        method="put",
        path="/v1/chargebacks/{id}",
        evidence=(
            f"measured {SANDBOX_PROBE_DATE}, PUT /v1/chargebacks/<id> answers "
            "404 'Request method 'PUT' is not supported' with and without the "
            "sandbox token — the chargebacks service itself names the verb. "
            "mercadopago 3.5.0 chargeback.py calls only search and get"
        ),
    ),
    DeadOperation(
        method="put",
        path="/v1/payments/{id}/cancellations",
        evidence=(
            f"measured {SANDBOX_PROBE_DATE}, it answers the edge's 404 "
            "'resource not found' with and without the sandbox token, the "
            "same body a made-up path gets, while PUT /v1/payments/<id> "
            "reaches the payments service (400 'Bad JSON format')"
        ),
    ),
    DeadOperation(
        method="patch",
        path="/instore/integrator",
        evidence=(
            f"measured {SANDBOX_PROBE_DATE}, PATCH, POST and PUT on "
            "/instore/integrator all answer the edge's 404 'resource not "
            "found' with and without the sandbox token. The GET on the same "
            "path was removed on 2026-08-28"
        ),
    ),
    DeadOperation(
        method="put",
        path="/mpmobile/instore/qr/{user_id}/{external_id}",
        evidence=(
            f"measured {SANDBOX_PROBE_DATE}, PUT answers 405 'Not Allowed' "
            "from the edge proxy with and without the sandbox token, as does "
            "PATCH. POST on the same path reaches the service (400 "
            "'invalid_caller_id' with the token), but turning the PUT into a "
            "POST would be a guess about the operation, so it is dropped "
            "rather than moved"
        ),
    ),
    DeadOperation(
        method="get",
        path="/v1/account/release_report",
        evidence=(
            f"measured {SELLER_PROBE_DATE} with a test seller's token, GET "
            "answers 405 'Method GET is not supported' while "
            "`/v1/account/release_report/list` and `/search` answer 200"
        ),
    ),
    DeadOperation(
        method="get",
        path="/v1/account/settlement_report",
        evidence=(
            f"measured {SELLER_PROBE_DATE} with a test seller's token, GET "
            "answers 404 'Resource /account/settlement_report not found.' "
            "while `/v1/account/settlement_report/list` and `/search` "
            "answer 200"
        ),
    ),
)
"""Operations the sandbox answered as unrouted, kept and marked rather than removed.

Measured on :data:`SANDBOX_PROBE_DATE` with their own verb, by requests that
cannot succeed (malformed body, an id that does not exist); each answered
the way a made-up path does. They stay in the client because removing a
public method is a breaking change this measurement alone does not
justify; :data:`UNROUTED_NOTE` puts the measurement in the docstring a
consumer reads instead.
"""

UNROUTED_NOTE: str = (
    "\n\n**Not routed.** Probed against the sandbox and answered the way a "
    "path the API does not route answers — {evidence}."
)
"""Appended to an operation in :data:`UNROUTED_OPERATIONS`, filled per entry."""

ADDED_OPERATIONS: tuple[AddedOperation, ...] = (
    AddedOperation(
        method="get",
        path="/users/me",
        operation_id="getAuthenticatedUser",
        summary="Get the authenticated user",
        description=(
            "Returns the account the credentials belong to.\n\n"
            "Absent from the vendored document. The response is modelled "
            f"from the one the sandbox returned on {SANDBOX_PROBE_DATE}: "
            "every declared field was observed, none is required, and "
            "fields not declared are kept as extra fields rather than "
            "dropped."
        ),
        source="resources/user.py:get",
        response_schema="AuthenticatedUser",
    ),
    AddedOperation(
        method="get",
        path="/v1/advanced_payments/search",
        operation_id="searchAdvancedPayments",
        summary="Search advanced payments",
        description=(
            "Searches advanced payments matching the given filters.\n\n"
            "Absent from the vendored document. `limit` and `offset` are "
            "declared because every other search in this document declares "
            "them — that is this document's convention, not a measurement. "
            "The remaining filters and the response are not modelled."
        ),
        source="resources/advanced_payment.py:search",
        query=("limit", "offset"),
    ),
    AddedOperation(
        method="get",
        path="/v1/advanced_payments/{advanced_payment_id}/refunds",
        operation_id="listDisbursementRefunds",
        summary="List the refunds of an advanced payment",
        description=(
            "Lists every disbursement refund of one advanced payment.\n\n"
            "Absent from the vendored document, and invisible to a reader "
            "that only follows literal arguments: Mercado Pago's SDK builds "
            "this URL through a local variable. The response is not modelled."
        ),
        source="resources/disbursement_refund.py:list_all",
    ),
    AddedOperation(
        method="post",
        path="/v1/advanced_payments/{advanced_payment_id}/refunds",
        operation_id="createDisbursementRefunds",
        summary="Refund an advanced payment",
        description=(
            "Creates a refund covering the advanced payment's "
            "disbursements.\n\n"
            "Absent from the vendored document. Neither the body nor the "
            "response is modelled — nobody here has credentials to observe "
            "either — so both are `dict[str, Any]`."
        ),
        source="resources/disbursement_refund.py:create_all",
        has_body=True,
    ),
    AddedOperation(
        method="post",
        path=(
            "/v1/advanced_payments/{advanced_payment_id}"
            "/disbursements/{disbursement_id}/refunds"
        ),
        operation_id="createDisbursementRefund",
        summary="Refund one disbursement of an advanced payment",
        description=(
            "Refunds a single disbursement, in full or by amount.\n\n"
            "Absent from the vendored document, and built through a local "
            "variable in Mercado Pago's SDK. Neither the body nor the response "
            "is modelled."
        ),
        source="resources/disbursement_refund.py:create",
        has_body=True,
    ),
    AddedOperation(
        method="post",
        path="/v1/advanced_payments/{advanced_payment_id}/disburses",
        operation_id="updateAdvancedPaymentReleaseDate",
        summary="Update the release date of a disbursement",
        description=(
            "Moves the money release date of an advanced payment's "
            "disbursements.\n\n"
            "Absent from the vendored document. Neither the body nor the "
            "response is modelled."
        ),
        source="resources/advanced_payment.py:update_release_date",
        has_body=True,
    ),
    AddedOperation(
        method="get",
        path="/v1/chargebacks/search",
        operation_id="searchChargebacks",
        summary="Search chargebacks",
        description=(
            "Searches the chargebacks of one payment.\n\n"
            "Absent from the vendored document. Measured on "
            f"{CHARGEBACK_PROBE_DATE} with a test seller's token: without "
            "`payment_id` the call answers `400 Wrong parameters in Search "
            "Cases` (also with only `limit` and `offset`, or only a date "
            "filter); with it, `200` and the paging envelope modelled here. "
            "`limit=10` came back as `paging.limit` 25, so `limit` and "
            "`offset` are not declared. The items of `results` were never "
            "observed — every search returned none — and stay untyped."
        ),
        source="resources/chargeback.py:search",
        required_query=("payment_id",),
        response_schema="ChargebackSearchResponse",
        observed_on=CHARGEBACK_PROBE_DATE,
    ),
)
"""Operations the provider's SDK calls and the vendored document omits.

Every one is confirmed twice: the SDK calls it, and an unauthenticated
request to the path answers ``401`` or ``400`` rather than ``404``.

Their bodies and responses are ``dict[str, Any]`` on purpose. The path and
the verb are measured; the shape is not, and this repository has no Mercado
Pago credentials to observe it. Declaring a shape nobody measured is the
defect ``tempest-fastapi-sdk`` 0.259.0 shipped on OpenPix — with the
difference that there, not even the endpoint had a source.
"""


@dataclass(frozen=True)
class OverlayReport:
    """What :func:`apply` changed.

    Attributes:
        moved_paths (tuple[str, ...]): ``METHOD wrong -> right`` per
            operation rewritten.
        added_operations (tuple[str, ...]): ``METHOD path`` per operation
            declared from the SDK.
        removed_operations (tuple[str, ...]): ``METHOD path`` per operation
            dropped as unrouted.
        unverified_operations (tuple[str, ...]): ``METHOD path`` per
            operation no source vouches for, each marked in its own
            description.
        unrouted_operations (tuple[str, ...]): ``METHOD path`` per
            operation marked with :data:`UNROUTED_NOTE`.
        deprecated_operations (tuple[str, ...]): ``METHOD path`` per
            operation removed by :data:`DEPRECATED_OPERATIONS`.
        pruned_schemas (tuple[str, ...]): Component schemas only those
            operations reached, removed with them.
        collisions (tuple[str, ...]): Corrections left in place because the
            destination already declares that verb. Reported rather than
            resolved: which of the two is right is a question about the
            API, not about this file.
    """

    moved_paths: tuple[str, ...] = ()
    added_operations: tuple[str, ...] = ()
    removed_operations: tuple[str, ...] = ()
    unverified_operations: tuple[str, ...] = ()
    unrouted_operations: tuple[str, ...] = ()
    deprecated_operations: tuple[str, ...] = ()
    pruned_schemas: tuple[str, ...] = ()
    collisions: tuple[str, ...] = ()


def normalise(method: str, path: str) -> tuple[str, str]:
    """Spell one operation the way the pinned inventories spell it.

    Args:
        method (str): The HTTP verb, any case.
        path (str): The path template, with named placeholders.

    Returns:
        tuple[str, str]: Upper-case verb, and the path with every
        placeholder collapsed to ``{}`` and no trailing slash.
    """
    collapsed = re.sub(r"\{[^}]*\}", "{}", path).rstrip("/") or "/"
    return method.upper(), collapsed


def _mark_unverified(paths: dict[str, Any]) -> tuple[str, ...]:
    """Append :data:`UNVERIFIED_NOTE` to every operation nothing vouches for.

    Args:
        paths (dict[str, Any]): The document's ``paths`` block, patched in
            place.

    Returns:
        tuple[str, ...]: ``METHOD path`` for each operation marked.

    Three sources can vouch for an operation: the provider's own SDK calls
    it, an unauthenticated ``GET`` probe found it routed (only entries the
    SDK also calls remain there), or a sandbox probe told it apart from a
    made-up sibling path (:data:`SANDBOX_ROUTED_OPERATIONS`,
    :data:`SELLER_ROUTED_GETS`). Everything else is
    carried on the word of a document whose origin is unrecorded, and
    saying so in the generated docstring is the difference between an
    operation a consumer can rely on and one they should verify before
    building on.
    """
    unrouted = {normalise(entry.method, entry.path) for entry in UNROUTED_OPERATIONS}
    marked: list[str] = []
    for path, item in paths.items():
        if not isinstance(item, dict):
            continue
        for method, operation in item.items():
            if method not in _VERBS or not isinstance(operation, dict):
                continue
            key = normalise(method, str(path))
            if (
                key in OFFICIAL_SDK_CALLS
                or key in PROBED_OPERATIONS
                or key in SANDBOX_ROUTED_OPERATIONS
                or key in SELLER_ROUTED_GETS
                or key in unrouted
            ):
                continue
            description = str(operation.get("description") or "")
            if UNVERIFIED_NOTE.strip() in description:
                continue
            operation["description"] = description + UNVERIFIED_NOTE
            marked.append(f"{method.upper()} {path}")
    return tuple(marked)


def _reachable_schemas(document: dict[str, Any]) -> set[str]:
    """Name every component schema an operation reaches, transitively.

    Args:
        document (dict[str, Any]): The specification.

    Returns:
        set[str]: Names under ``components.schemas`` reachable from any
        operation in ``paths``.

    Used to prune what :data:`DEPRECATED_OPERATIONS` leaves behind, and
    only that: :func:`apply` compares the set before and after removing
    those operations, so a schema that was already unreferenced in the
    vendored document stays — that is the provider's document, not a
    consequence of this module.
    """
    stored = (document.get("components") or {}).get("schemas") or {}
    found: set[str] = set()
    pending: list[str] = list(_schema_refs(document.get("paths") or {}))
    while pending:
        name = pending.pop()
        if name in found:
            continue
        found.add(name)
        pending.extend(_schema_refs(stored.get(name) or {}))
    return found


def _schema_refs(node: object) -> list[str]:
    """Collect the component schema names a node references.

    Args:
        node (object): Any part of the document.

    Returns:
        list[str]: Names from every ``$ref`` to ``#/components/schemas/``.
    """
    prefix = "#/components/schemas/"
    names: list[str] = []
    stack: list[object] = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            ref = current.get("$ref")
            if isinstance(ref, str) and ref.startswith(prefix):
                names.append(ref.removeprefix(prefix))
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return names


def _mark_unrouted(paths: dict[str, Any]) -> tuple[str, ...]:
    """Append :data:`UNROUTED_NOTE` to every operation in :data:`UNROUTED_OPERATIONS`.

    Args:
        paths (dict[str, Any]): The document's ``paths`` block, patched in
            place.

    Returns:
        tuple[str, ...]: ``METHOD path`` for each operation marked. An
        operation already carrying the note is skipped, so applying twice
        does not stack it.
    """
    marked: list[str] = []
    for unrouted in UNROUTED_OPERATIONS:
        item = paths.get(unrouted.path)
        if not isinstance(item, dict):
            continue
        operation = item.get(unrouted.method)
        if not isinstance(operation, dict):
            continue
        description = str(operation.get("description") or "")
        if "**Not routed.**" in description:
            continue
        note = UNROUTED_NOTE.format(evidence=unrouted.evidence)
        operation["description"] = description + note
        marked.append(f"{unrouted.method.upper()} {unrouted.path}")
    return tuple(marked)


def _operation(added: AddedOperation) -> dict[str, Any]:
    """Render one added operation as an OpenAPI operation object.

    Args:
        added (AddedOperation): The operation to render.

    Returns:
        dict[str, Any]: The operation object, ready to attach to a path.
    """
    response: dict[str, Any] = dict(_FREE_OBJECT)
    description = "The provider's response, unmodelled."
    if added.response_schema is not None:
        response = {"$ref": f"#/components/schemas/{added.response_schema}"}
        description = f"The provider's response, as observed on {added.observed_on}."
    parameters: list[dict[str, Any]] = []
    for name in _path_parameters(added.path):
        parameters.append(
            {
                "name": name,
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            }
        )
    for name in added.required_query:
        parameters.append(
            {
                "name": name,
                "in": "query",
                "required": True,
                "schema": {"type": "string"},
            }
        )
    for name in added.query:
        parameters.append(
            {
                "name": name,
                "in": "query",
                "required": False,
                "schema": {"type": "integer"},
            }
        )
    operation: dict[str, Any] = {
        "operationId": added.operation_id,
        "summary": added.summary,
        "description": (
            f"{added.description}\n\n"
            f"Declared by `scripts/mercadopago_overlay.py` from "
            f"mercadopago {OFFICIAL_SDK_VERSION} `{added.source}`."
        ),
        "parameters": parameters,
        "responses": {
            "200": {
                "description": description,
                "content": {"application/json": {"schema": response}},
            }
        },
    }
    if added.has_body:
        operation["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": dict(_FREE_OBJECT)}},
        }
    return operation


def _path_parameters(path: str) -> list[str]:
    """Read the placeholders a path template interpolates.

    Args:
        path (str): The path template.

    Returns:
        list[str]: The placeholder names, in template order.
    """
    names: list[str] = []
    for chunk in path.split("{")[1:]:
        head, _, _ = chunk.partition("}")
        if head:
            names.append(head)
    return names


def apply(document: dict[str, Any]) -> tuple[dict[str, Any], OverlayReport]:
    """Return a corrected copy of the specification.

    Args:
        document (dict[str, Any]): The loaded vendored specification.

    Returns:
        tuple[dict[str, Any], OverlayReport]: The patched document and a
        summary of what changed. The input is not mutated.

    Corrections move one verb at a time, because a destination that already
    exists is the normal case rather than the exception: ``/v1/customers/
    {id}`` already carries ``get`` and ``put``, and the correction only adds
    the ``delete`` that was misspelled. Moving the whole path item would
    drop the two that were already right.

    Every family retires on its own — a correction whose source path is
    gone, an addition the document already declares, a removal of an
    operation nobody declares any more — so a future document that no
    longer needs this file produces an empty report instead of an error.
    """
    patched = copy.deepcopy(document)
    paths = patched.get("paths")
    if not isinstance(paths, dict):
        return patched, OverlayReport()

    moved: list[str] = []
    collisions: list[str] = []
    for correction in PATH_CORRECTIONS:
        source = paths.get(correction.wrong)
        if not isinstance(source, dict) or correction.method not in source:
            continue
        target = paths.setdefault(correction.right, {})
        if not isinstance(target, dict):
            continue
        verb = correction.method
        if verb in target:
            collisions.append(f"{verb.upper()} {correction.right} already declared")
            continue
        target[verb] = source.pop(verb)
        moved.append(f"{verb.upper()} {correction.wrong} -> {correction.right}")
        if not any(key in _VERBS for key in source):
            paths.pop(correction.wrong)

    removed: list[str] = []
    for dead in DEAD_OPERATIONS:
        item = paths.get(dead.path)
        if not isinstance(item, dict) or dead.method not in item:
            continue
        item.pop(dead.method)
        removed.append(f"{dead.method.upper()} {dead.path}")
        if not any(key in _VERBS for key in item):
            paths.pop(dead.path)

    reachable_before = _reachable_schemas(patched)
    deprecated: list[str] = []
    for retired in DEPRECATED_OPERATIONS:
        item = paths.get(retired.path)
        if not isinstance(item, dict) or retired.method not in item:
            continue
        item.pop(retired.method)
        deprecated.append(f"{retired.method.upper()} {retired.path}")
        if not any(key in _VERBS for key in item):
            paths.pop(retired.path)
    orphaned = reachable_before - _reachable_schemas(patched)
    components = patched.get("components")
    if orphaned and isinstance(components, dict):
        stored = components.get("schemas")
        if isinstance(stored, dict):
            for name in orphaned:
                stored.pop(name, None)

    for schema_name, properties in LIFTED_ENUMS.items():
        lift_enum(patched, schema_name, properties)

    schemas = patched.setdefault("components", {}).setdefault("schemas", {})
    if isinstance(schemas, dict):
        for name, schema in OBSERVED_SCHEMAS.items():
            schemas.setdefault(name, copy.deepcopy(schema))

    added: list[str] = []
    for operation in ADDED_OPERATIONS:
        item = paths.setdefault(operation.path, {})
        if not isinstance(item, dict) or operation.method in item:
            continue
        item[operation.method] = _operation(operation)
        added.append(f"{operation.method.upper()} {operation.path}")

    return patched, OverlayReport(
        moved_paths=tuple(moved),
        added_operations=tuple(added),
        removed_operations=tuple(removed),
        deprecated_operations=tuple(deprecated),
        pruned_schemas=tuple(sorted(orphaned)),
        unverified_operations=_mark_unverified(paths),
        unrouted_operations=_mark_unrouted(paths),
        collisions=tuple(collisions),
    )


__all__: list[str] = [
    "ADDED_OPERATIONS",
    "DEAD_OPERATIONS",
    "DEPRECATED_OPERATIONS",
    "LIFTED_ENUMS",
    "OBSERVED_SCHEMAS",
    "OFFICIAL_SDK_CALLS",
    "OFFICIAL_SDK_VERSION",
    "PATH_CORRECTIONS",
    "PROBED_OPERATIONS",
    "PROBE_DATE",
    "PROVIDER_DEPRECATED_SDK_CALLS",
    "SANDBOX_PROBE_DATE",
    "SANDBOX_ROUTED_OPERATIONS",
    "SDK_COVERAGE_DATE",
    "SDK_COVERAGE_DISAGREEMENTS",
    "SDK_COVERAGE_TOTALS",
    "SDK_COVERAGE_URL",
    "SELLER_PROBE_DATE",
    "SELLER_ROUTED_GETS",
    "UNROUTED_NOTE",
    "UNROUTED_OPERATIONS",
    "UNVERIFIED_NOTE",
    "AddedOperation",
    "DeadOperation",
    "OverlayReport",
    "PathCorrection",
    "apply",
]
