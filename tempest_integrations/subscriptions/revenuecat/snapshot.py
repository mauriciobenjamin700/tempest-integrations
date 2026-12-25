"""Translate a RevenueCat event into one normalized subscription state.

The service decides what a state **means** — which plan unlocks what, how
long a grace period lasts in the product, what a refund takes away. What it
should not have to re-derive from twenty-one event types is the state
itself. :func:`normalize` does that one step, and nothing past it: it
returns a :class:`SubscriptionSnapshot`, not an entitlement.

Every mapping below cites the line of RevenueCat's "Event Types and Fields"
page (https://www.revenuecat.com/docs/integrations/webhooks/event-types-and-fields)
that justifies it:

* ``SUBSCRIPTION_PAUSED`` — "Don't revoke access on this event. Revoke access
  only on ``EXPIRATION`` with expiration reason ``SUBSCRIPTION_PAUSED``." So
  it maps to :attr:`SubscriptionStatusEnum.PAUSE_SCHEDULED`, and the
  ``EXPIRATION`` with that reason maps to ``PAUSED``.
* ``BILLING_ISSUE`` — "This doesn't mean the subscription has expired", and
  "You can safely ignore this event if you listen for ``CANCELLATION`` with
  ``cancel_reason=BILLING_ERROR``". Both map to ``BILLING_ISSUE``.
* ``CANCELLATION`` with ``CUSTOMER_SUPPORT`` — the reasons table says the
  customer received a refund. It maps to ``REFUNDED``; any other reason maps
  to ``CANCELLED`` (renewal turned off, the period runs to its end).
* ``PRODUCT_CHANGE`` — "This doesn't mean the new subscription is in effect
  immediately." It maps to ``ACTIVE`` with ``new_product_id`` set; the
  subscription itself did not stop.
* ``TEMPORARY_ENTITLEMENT_GRANT`` — a short-term grant (at most 24 hours)
  during a store outage; expect an ``INITIAL_PURCHASE`` or an ``EXPIRATION``
  afterwards. It maps to ``TEMPORARY_GRANT``.
* Events that do not change a subscription's state (``TEST``, ``TRANSFER``,
  ``EXPERIMENT_ENROLLMENT``, ``VIRTUAL_CURRENCY_TRANSACTION``,
  ``SUBSCRIBER_ALIAS``, ``PURCHASE_REDEEMED``, ``INVOICE_ISSUANCE``, the two
  ``PRICE_INCREASE_CONSENT_*``) map to ``NO_CHANGE``. ``TRANSFER`` moves
  purchases between App User IDs and carries no ``app_user_id``: the
  snapshot names both sides in ``transferred_from`` / ``transferred_to``,
  and the account in ``transferred_from`` lost its entitlements — a handler
  keyed on ``app_user_id`` alone never revokes it. The webhooks page also
  recommends re-reading the customer through ``GET /subscribers`` after any
  webhook.
* A type this release does not know maps to ``UNKNOWN`` instead of raising:
  RevenueCat documents that new event types may appear without an API
  version change.

An event is one moment. For what is true now, read the customer with
``GET /subscribers`` and pass the answer to :func:`subscription_state`, which
returns a :class:`SubscriptionState`.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from tempest_common.enums import BaseStrEnum

from tempest_integrations.subscriptions.revenuecat.events import (
    RevenueCatEventTypeEnum,
    RevenueCatPeriodTypeEnum,
    RevenueCatReasonEnum,
    RevenueCatStoreEnum,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatCustomerInfo,
    RevenueCatEntitlement,
    RevenueCatEvent,
    RevenueCatSubscriber,
    RevenueCatSubscription,
)


class SubscriptionStatusEnum(BaseStrEnum):
    """Normalized state of a subscription after one event.

    * ``TRIAL`` — active, in a free trial period.
    * ``ACTIVE`` — active and paid (or a one-off purchase).
    * ``CANCELLED`` — renewal turned off; access normally lasts until
      ``period_end``.
    * ``BILLING_ISSUE`` — a charge failed; not expired. ``grace_period_end``
      says how long the store keeps trying, when it has a grace period.
    * ``PAUSE_SCHEDULED`` — a Google Play pause starts at the end of the
      period; access continues until then.
    * ``PAUSED`` — the pause started; access is gone until it resumes.
    * ``EXPIRED`` — access should be removed.
    * ``REFUNDED`` — the latest period was refunded.
    * ``TEMPORARY_GRANT`` — RevenueCat granted access for at most 24 hours
      while it could not validate the purchase.
    * ``NO_CHANGE`` — a documented event that does not move the state.
    * ``UNKNOWN`` — an event type this release does not know.
    """

    TRIAL = "trial"
    ACTIVE = "active"
    CANCELLED = "cancelled"
    BILLING_ISSUE = "billing_issue"
    PAUSE_SCHEDULED = "pause_scheduled"
    PAUSED = "paused"
    EXPIRED = "expired"
    REFUNDED = "refunded"
    TEMPORARY_GRANT = "temporary_grant"
    NO_CHANGE = "no_change"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class SubscriptionSnapshot:
    """The subscription state one event leaves behind.

    A dataclass rather than a schema: it is a value the service reads and
    branches on, and keeping :attr:`status` an enum member (not a bare
    string) keeps ``snapshot.status is SubscriptionStatusEnum.EXPIRED``
    true.

    Attributes:
        status (SubscriptionStatusEnum): The normalized state.
        event_id (str): The event it came from.
        event_type (str): The event type, as delivered.
        app_user_id (str | None): Last seen App User ID.
        original_app_user_id (str | None): First App User ID.
        aliases (tuple[str, ...]): Every App User ID of the subscriber.
        product_id (str | None): Product of the subscription.
        new_product_id (str | None): Product switched to, on a
            ``PRODUCT_CHANGE``.
        entitlement_ids (tuple[str, ...]): Entitlements of the product.
        period_type (str | None): ``TRIAL``, ``INTRO``, ``NORMAL``, ...
        store (str | None): Store of the purchase.
        environment (str | None): ``SANDBOX`` or ``PRODUCTION``.
        purchased_at (datetime | None): Start of the period, UTC.
        period_end (datetime | None): End of the period, UTC; ``None`` for a
            lifetime or one-off purchase.
        grace_period_end (datetime | None): End of the grace period, UTC.
        reason (str | None): ``cancel_reason`` or ``expiration_reason``.
        event_at (datetime | None): When RevenueCat generated the event, UTC.
            Order by this to discard a late delivery of an older event.
        transferred_from (tuple[str, ...]): On ``TRANSFER``, the App User
            IDs that lost the purchases (and their entitlements).
        transferred_to (tuple[str, ...]): On ``TRANSFER``, the App User IDs
            that received them.
    """

    status: SubscriptionStatusEnum
    event_id: str
    event_type: str
    app_user_id: str | None = None
    original_app_user_id: str | None = None
    aliases: tuple[str, ...] = field(default_factory=tuple)
    product_id: str | None = None
    new_product_id: str | None = None
    entitlement_ids: tuple[str, ...] = field(default_factory=tuple)
    period_type: str | None = None
    store: str | None = None
    environment: str | None = None
    purchased_at: datetime | None = None
    period_end: datetime | None = None
    grace_period_end: datetime | None = None
    reason: str | None = None
    event_at: datetime | None = None
    transferred_from: tuple[str, ...] = field(default_factory=tuple)
    transferred_to: tuple[str, ...] = field(default_factory=tuple)


_E = RevenueCatEventTypeEnum

_NO_CHANGE_EVENTS: frozenset[str] = frozenset(
    {
        _E.TEST.value,
        _E.TRANSFER.value,
        _E.EXPERIMENT_ENROLLMENT.value,
        _E.VIRTUAL_CURRENCY_TRANSACTION.value,
        _E.SUBSCRIBER_ALIAS.value,
        _E.PURCHASE_REDEEMED.value,
        _E.INVOICE_ISSUANCE.value,
        _E.PRICE_INCREASE_CONSENT_REQUIRED.value,
        _E.PRICE_INCREASE_CONSENT_APPROVED.value,
    }
)
"""Documented events that do not move a subscription's state."""

_ACTIVE_EVENTS: frozenset[str] = frozenset(
    {
        _E.INITIAL_PURCHASE.value,
        _E.RENEWAL.value,
        _E.UNCANCELLATION.value,
        _E.NON_RENEWING_PURCHASE.value,
        _E.PRODUCT_CHANGE.value,
        _E.SUBSCRIPTION_EXTENDED.value,
        _E.REFUND_REVERSED.value,
    }
)
"""Events after which the subscription is running (trial or paid)."""


def _from_ms(value: int | None) -> datetime | None:
    """Convert RevenueCat's epoch milliseconds into an aware UTC datetime.

    Args:
        value (int | None): Milliseconds since the epoch.

    Returns:
        datetime | None: The instant, or ``None`` when absent.
    """
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC)


def _status(event: RevenueCatEvent) -> SubscriptionStatusEnum:
    """Pick the normalized status for one event.

    Args:
        event (RevenueCatEvent): The event.

    Returns:
        SubscriptionStatusEnum: See the module docstring for each rule.
    """
    kind = event.type
    if kind in _ACTIVE_EVENTS:
        if event.period_type == RevenueCatPeriodTypeEnum.TRIAL:
            return SubscriptionStatusEnum.TRIAL
        return SubscriptionStatusEnum.ACTIVE
    if kind == _E.CANCELLATION:
        if event.cancel_reason == RevenueCatReasonEnum.CUSTOMER_SUPPORT:
            return SubscriptionStatusEnum.REFUNDED
        if event.cancel_reason == RevenueCatReasonEnum.BILLING_ERROR:
            return SubscriptionStatusEnum.BILLING_ISSUE
        return SubscriptionStatusEnum.CANCELLED
    if kind == _E.BILLING_ISSUE:
        return SubscriptionStatusEnum.BILLING_ISSUE
    if kind == _E.SUBSCRIPTION_PAUSED:
        return SubscriptionStatusEnum.PAUSE_SCHEDULED
    if kind == _E.EXPIRATION:
        if event.expiration_reason == RevenueCatReasonEnum.SUBSCRIPTION_PAUSED:
            return SubscriptionStatusEnum.PAUSED
        return SubscriptionStatusEnum.EXPIRED
    if kind == _E.TEMPORARY_ENTITLEMENT_GRANT:
        return SubscriptionStatusEnum.TEMPORARY_GRANT
    if kind in _NO_CHANGE_EVENTS:
        return SubscriptionStatusEnum.NO_CHANGE
    return SubscriptionStatusEnum.UNKNOWN


def normalize(event: RevenueCatEvent) -> SubscriptionSnapshot:
    """Reduce one RevenueCat event to a :class:`SubscriptionSnapshot`.

    Never raises on an event type: an unknown one gives
    :attr:`SubscriptionStatusEnum.UNKNOWN` with the identity fields filled,
    so the service can log it and move on.

    Args:
        event (RevenueCatEvent): The parsed event.

    Returns:
        SubscriptionSnapshot: The state and the fields that go with it.
    """
    return SubscriptionSnapshot(
        status=_status(event),
        event_id=event.id,
        event_type=event.type,
        app_user_id=event.app_user_id,
        original_app_user_id=event.original_app_user_id,
        aliases=tuple(event.aliases),
        product_id=event.product_id,
        new_product_id=event.new_product_id,
        entitlement_ids=tuple(event.entitlement_ids),
        period_type=event.period_type,
        store=event.store,
        environment=event.environment,
        purchased_at=_from_ms(event.purchased_at_ms),
        period_end=_from_ms(event.expiration_at_ms),
        grace_period_end=_from_ms(event.grace_period_expiration_at_ms),
        reason=event.cancel_reason or event.expiration_reason,
        event_at=_from_ms(event.event_timestamp_ms),
        transferred_from=tuple(event.transferred_from),
        transferred_to=tuple(event.transferred_to),
    )


@dataclass(frozen=True, slots=True)
class SubscriptionState:
    """What a customer has at one instant, read from ``GET /subscribers``.

    It describes **one** entitlement, the one :func:`subscription_state`
    chose. When :attr:`is_active` is ``False`` and :attr:`entitlement_id` is
    set, the fields describe the entitlement that ended last.

    Attributes:
        is_active (bool): Whether the entitlement grants access.
        entitlement_id (str | None): The entitlement described here; ``None``
            when the customer has none of the ones asked for.
        active_entitlement_ids (tuple[str, ...]): Every active entitlement
            among the ones asked for, sorted.
        product_id (str | None): Product that grants it. RevenueCat may leave
            it out while it cannot validate the purchase with the store.
        expires_at (datetime | None): When access ends, UTC, grace period
            included; ``None`` for lifetime or for no entitlement.
        is_lifetime (bool): Whether the entitlement never expires.
        will_renew (bool | None): Whether the store is expected to charge
            again; ``None`` when the purchase is not in the answer. ``True``
            on an expired entitlement means a renewal not confirmed yet.
        is_trial (bool): Whether the period is a free trial.
        is_sandbox (bool | None): Whether the purchase is a sandbox one;
            ``None`` when the purchase is not in the answer.
        in_grace_period (bool): Whether access continues only because the
            store is still retrying a failed charge.
        unsubscribed_at (datetime | None): When auto-renew was turned off.
        billing_issue_at (datetime | None): When a charge failed; cleared by
            RevenueCat once it is solved.
        refunded_at (datetime | None): When a refund was detected. It does not
            say that access ended: read :attr:`is_active`.
    """

    is_active: bool
    entitlement_id: str | None = None
    active_entitlement_ids: tuple[str, ...] = field(default_factory=tuple)
    product_id: str | None = None
    expires_at: datetime | None = None
    is_lifetime: bool = False
    will_renew: bool | None = None
    is_trial: bool = False
    is_sandbox: bool | None = None
    in_grace_period: bool = False
    unsubscribed_at: datetime | None = None
    billing_issue_at: datetime | None = None
    refunded_at: datetime | None = None


_NO_SUBSCRIPTION: RevenueCatSubscription = RevenueCatSubscription()
"""Stands for a subscription that is not in the answer: every field empty."""


def _utc(value: datetime | None) -> datetime | None:
    """Read a date of the payload in UTC.

    Args:
        value (datetime | None): The date; without an offset it is UTC.

    Returns:
        datetime | None: The same instant in UTC, or ``None`` when absent.
    """
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _open_grace_end(
    entitlement: RevenueCatEntitlement, subscription: RevenueCatSubscription | None
) -> datetime | None:
    """Return the end of a grace period that still counts.

    Args:
        entitlement (RevenueCatEntitlement): The entitlement.
        subscription (RevenueCatSubscription | None): Its subscription.

    Returns:
        datetime | None: ``None`` without a grace period, once the charge was
            solved, after a refund, and for Paddle, whose date is the end of
            the billing period.
    """
    if subscription is None:
        return _utc(entitlement.grace_period_expires_date)
    if (
        subscription.billing_issues_detected_at is None
        or subscription.refunded_at is not None
        or (subscription.store or "").upper() == RevenueCatStoreEnum.PADDLE
    ):
        return None
    return _utc(
        subscription.grace_period_expires_date or entitlement.grace_period_expires_date
    )


def _will_renew(
    entitlement: RevenueCatEntitlement,
    subscription: RevenueCatSubscription | None,
    *,
    one_off: bool,
) -> bool | None:
    """Tell whether the store is expected to charge again.

    Args:
        entitlement (RevenueCatEntitlement): The entitlement.
        subscription (RevenueCatSubscription | None): Its subscription.
        one_off (bool): Whether it came from a non-subscription purchase.

    Returns:
        bool | None: ``None`` when no purchase says.
    """
    if entitlement.expires_date is None:
        return False
    if subscription is None:
        return False if one_off else None
    return not (
        subscription.unsubscribe_detected_at is not None
        or subscription.billing_issues_detected_at is not None
        or (subscription.store or "").upper() == RevenueCatStoreEnum.PROMOTIONAL
        or (subscription.period_type or "").upper() == RevenueCatPeriodTypeEnum.PREPAID
    )


def _entitlement_state(
    subscriber: RevenueCatSubscriber, entitlement_id: str, at: datetime
) -> SubscriptionState:
    """Describe one entitlement of a customer.

    Args:
        subscriber (RevenueCatSubscriber): The customer.
        entitlement_id (str): A key of ``subscriber.entitlements``.
        at (datetime): The aware reference instant.

    Returns:
        SubscriptionState: The state, without ``active_entitlement_ids``.
    """
    entitlement = subscriber.entitlements[entitlement_id]
    product_id = entitlement.product_identifier
    subscription = subscriber.subscriptions.get(product_id or "")
    purchases = subscriber.non_subscriptions.get(product_id or "", [])
    known = subscription or _NO_SUBSCRIPTION
    is_sandbox = known.is_sandbox
    if subscription is None and purchases:
        flag = purchases[-1].get("is_sandbox")
        is_sandbox = flag if isinstance(flag, bool) else None

    expires_at = _utc(entitlement.expires_date)
    grace_end = _open_grace_end(entitlement, subscription)
    if expires_at is not None and grace_end is not None:
        expires_at = max(expires_at, grace_end)
    is_active = expires_at is None or at < expires_at
    return SubscriptionState(
        is_active=is_active,
        entitlement_id=entitlement_id,
        product_id=product_id,
        expires_at=expires_at,
        is_lifetime=expires_at is None,
        will_renew=_will_renew(entitlement, subscription, one_off=bool(purchases)),
        is_trial=(known.period_type or "").upper() == RevenueCatPeriodTypeEnum.TRIAL,
        is_sandbox=is_sandbox,
        in_grace_period=(
            expires_at is not None and grace_end is not None and at < grace_end
        ),
        unsubscribed_at=_utc(known.unsubscribe_detected_at),
        billing_issue_at=_utc(known.billing_issues_detected_at),
        refunded_at=_utc(known.refunded_at),
    )


def subscription_state(
    info: RevenueCatCustomerInfo,
    at: datetime,
    *,
    entitlement_ids: str | Collection[str] | None = None,
) -> SubscriptionState:
    """Reduce the answer of ``GET /subscribers`` to one state at ``at``.

    Among the active entitlements it picks a lifetime one first, then the one
    that ends last. With none active, it describes the one that ended last,
    with ``is_active=False``. It never raises because of a missing field.

    The rules, and the RevenueCat page behind each:

    * ``entitlements`` lists expired ones too, and ``expires_date`` is null
      for lifetime
      (https://www.revenuecat.com/docs/api-v1/customer-info-model).
      Access ends **at** ``expires_date``.
    * Access continues in a grace period, until
      ``grace_period_expires_date``. The dates of Paddle do not mark the end
      of access, so there only ``expires_date`` counts
      (https://www.revenuecat.com/docs/subscription-guidance/how-grace-periods-work).
      A date left over after ``billing_issues_detected_at`` was cleared does
      not extend anything.
    * ``unsubscribe_detected_at`` and ``billing_issues_detected_at`` do not
      end access: "may still be active" (customer info model).
    * A refund ends access only when RevenueCat moves ``expires_date``: a
      refund can be made without revoking
      (https://www.revenuecat.com/docs/subscription-guidance/refunds).
    * ``will_renew`` follows RevenueCat's own mobile SDKs: ``False`` for
      lifetime, promotional, prepaid, cancelled, or with a failed charge.

    Args:
        info (RevenueCatCustomerInfo): The answer of
            ``RevenueCatClient.get_subscriber``.
        at (datetime): The instant to evaluate, timezone-aware.
        entitlement_ids (str | Collection[str] | None): Consider only these
            entitlements. ``None`` considers all; an empty collection, none.

    Returns:
        SubscriptionState: The state.

    Raises:
        ValueError: If ``at`` has no timezone.
    """
    if at.tzinfo is None:
        raise ValueError("subscription_state: `at` needs a timezone")
    wanted = [entitlement_ids] if isinstance(entitlement_ids, str) else entitlement_ids
    states = [
        _entitlement_state(info.subscriber, name, at)
        for name in sorted(info.subscriber.entitlements)
        if wanted is None or name in wanted
    ]
    if not states:
        return SubscriptionState(is_active=False)
    chosen = max(
        states,
        key=lambda state: (
            state.is_lifetime,
            state.expires_at or datetime.min.replace(tzinfo=UTC),
        ),
    )
    active = tuple(
        state.entitlement_id
        for state in states
        if state.is_active and state.entitlement_id is not None
    )
    return replace(chosen, active_entitlement_ids=active)


__all__: list[str] = [
    "SubscriptionSnapshot",
    "SubscriptionState",
    "SubscriptionStatusEnum",
    "normalize",
    "subscription_state",
]
