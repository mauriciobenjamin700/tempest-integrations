"""``subscription_state``: what ``GET /subscribers`` says about access, at an instant.

Each case is a customer info body with the fields RevenueCat documents, read
at :data:`NOW`. No request leaves the process.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from tempest_integrations.subscriptions.revenuecat import (
    RevenueCatCustomerInfo,
    SubscriptionState,
    subscription_state,
)

NOW: datetime = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
PAST: str = "2026-06-01T00:00:00Z"
SOON: str = "2026-06-20T00:00:00Z"
LATER: str = "2026-07-15T00:00:00Z"
SOON_AT: datetime = datetime(2026, 6, 20, tzinfo=UTC)
LATER_AT: datetime = datetime(2026, 7, 15, tzinfo=UTC)
PAST_AT: datetime = datetime(2026, 6, 1, tzinfo=UTC)


def _info(
    entitlements: dict[str, Any] | None = None,
    subscriptions: dict[str, Any] | None = None,
    non_subscriptions: dict[str, Any] | None = None,
) -> RevenueCatCustomerInfo:
    return RevenueCatCustomerInfo.model_validate(
        {
            "subscriber": {
                "entitlements": entitlements or {},
                "subscriptions": subscriptions or {},
                "non_subscriptions": non_subscriptions or {},
            }
        }
    )


def _one(
    expires: str | None,
    *,
    entitlement: dict[str, Any] | None = None,
    **subscription: Any,
) -> RevenueCatCustomerInfo:
    """Build ``pro``, granted by the subscription ``monthly``."""
    return _info(
        {
            "pro": {
                "expires_date": expires,
                "product_identifier": "monthly",
                **(entitlement or {}),
            }
        },
        {
            "monthly": {
                "expires_date": expires,
                "period_type": "normal",
                "store": "app_store",
                "is_sandbox": False,
                **subscription,
            }
        },
    )


def test_nobody_without_an_entitlement_is_active() -> None:
    assert subscription_state(_info(), NOW) == SubscriptionState(is_active=False)


def test_a_paid_subscription() -> None:
    assert subscription_state(_one(LATER), NOW) == SubscriptionState(
        is_active=True,
        entitlement_id="pro",
        active_entitlement_ids=("pro",),
        product_id="monthly",
        expires_at=LATER_AT,
        will_renew=True,
        is_sandbox=False,
    )


def test_only_expired_reports_the_one_that_ended_last() -> None:
    info = _info(
        {
            "old": {"expires_date": "2025-01-01T00:00:00Z"},
            "pro": {"expires_date": PAST, "product_identifier": "monthly"},
        }
    )
    state = subscription_state(info, NOW)
    assert state.is_active is False
    assert state.active_entitlement_ids == ()
    assert (state.entitlement_id, state.product_id) == ("pro", "monthly")
    assert state.expires_at == PAST_AT


def test_access_ends_at_the_expiration_instant() -> None:
    info = _one(SOON)
    assert subscription_state(info, SOON_AT - timedelta(microseconds=1)).is_active
    assert not subscription_state(info, SOON_AT).is_active


def test_lifetime_wins_over_a_dated_one() -> None:
    info = _info(
        {
            "pro": {"expires_date": LATER, "product_identifier": "monthly"},
            "vip": {"expires_date": None, "product_identifier": "onetime"},
        },
        non_subscriptions={"onetime": [{"is_sandbox": False}, {"is_sandbox": True}]},
    )
    state = subscription_state(info, NOW)
    assert state.entitlement_id == "vip"
    assert state.is_lifetime is True
    assert state.expires_at is None
    assert state.will_renew is False
    assert state.is_sandbox is True
    assert state.active_entitlement_ids == ("pro", "vip")


def test_the_active_one_that_ends_last_wins() -> None:
    info = _info({"a": {"expires_date": LATER}, "b": {"expires_date": SOON}})
    state = subscription_state(info, NOW)
    assert state.entitlement_id == "a"
    assert state.active_entitlement_ids == ("a", "b")


def test_a_tie_does_not_depend_on_the_order_of_the_payload() -> None:
    for ids in (("a", "b"), ("b", "a")):
        info = _info({name: {"expires_date": LATER} for name in ids})
        assert subscription_state(info, NOW).entitlement_id == "a"


def test_only_the_entitlements_of_interest_count() -> None:
    info = _info(
        {
            "pro": {"expires_date": PAST},
            "ads": {"expires_date": None},
            "plus": {"expires_date": SOON},
        }
    )
    assert subscription_state(info, NOW, entitlement_ids="pro").is_active is False
    chosen = subscription_state(info, NOW, entitlement_ids=["pro", "plus", "gone"])
    assert chosen.entitlement_id == "plus"
    assert chosen.active_entitlement_ids == ("plus",)
    nothing = subscription_state(info, NOW, entitlement_ids=[])
    assert nothing == SubscriptionState(is_active=False)


def test_cancelled_keeps_access_until_the_period_ends() -> None:
    state = subscription_state(_one(LATER, unsubscribe_detected_at=PAST), NOW)
    assert state.is_active is True
    assert state.will_renew is False
    assert state.unsubscribed_at == PAST_AT


def test_a_billing_failure_is_not_the_end_of_access() -> None:
    state = subscription_state(_one(LATER, billing_issues_detected_at=PAST), NOW)
    assert state.is_active is True
    assert state.will_renew is False
    assert state.billing_issue_at == PAST_AT
    assert state.in_grace_period is False


def test_a_billing_failure_after_the_period_is_the_end() -> None:
    state = subscription_state(_one(PAST, billing_issues_detected_at=PAST), NOW)
    assert state.is_active is False


@pytest.mark.parametrize("expires", [PAST, SOON])
def test_grace_keeps_access(expires: str) -> None:
    """Holds whether or not ``expires_date`` already includes the grace."""
    info = _one(
        expires, billing_issues_detected_at=PAST, grace_period_expires_date=SOON
    )
    state = subscription_state(info, NOW)
    assert state.is_active is True
    assert state.in_grace_period is True
    assert state.expires_at == SOON_AT


def test_grace_over_is_over() -> None:
    info = _one(PAST, billing_issues_detected_at=PAST, grace_period_expires_date=PAST)
    state = subscription_state(info, NOW)
    assert (state.is_active, state.in_grace_period) == (False, False)


def test_grace_left_over_from_a_solved_failure_extends_nothing() -> None:
    info = _one(SOON, grace_period_expires_date=LATER)
    state = subscription_state(info, NOW)
    assert state.expires_at == SOON_AT
    assert state.in_grace_period is False


def test_grace_is_read_from_the_entitlement_without_a_subscription() -> None:
    info = _info({"pro": {"expires_date": PAST, "grace_period_expires_date": SOON}})
    state = subscription_state(info, NOW)
    assert (state.is_active, state.in_grace_period) == (True, True)


def test_the_grace_date_of_paddle_is_ignored() -> None:
    info = _one(
        PAST,
        store="paddle",
        billing_issues_detected_at=PAST,
        grace_period_expires_date=SOON,
    )
    state = subscription_state(info, NOW)
    assert (state.is_active, state.in_grace_period) == (False, False)


def test_a_refund_that_ended_access() -> None:
    info = _one(
        PAST,
        refunded_at=PAST,
        billing_issues_detected_at=PAST,
        grace_period_expires_date=SOON,
    )
    state = subscription_state(info, NOW)
    assert state.is_active is False
    assert state.refunded_at == PAST_AT


def test_a_refund_that_kept_access_is_reported() -> None:
    state = subscription_state(_one(LATER, refunded_at=PAST), NOW)
    assert state.is_active is True
    assert state.refunded_at == PAST_AT


@pytest.mark.parametrize("period_type", ["trial", "TRIAL"])
def test_trial(period_type: str) -> None:
    state = subscription_state(_one(SOON, period_type=period_type), NOW)
    assert (state.is_active, state.is_trial, state.will_renew) == (True, True, True)


def test_an_intro_price_is_not_a_trial() -> None:
    assert not subscription_state(_one(SOON, period_type="intro"), NOW).is_trial


def test_sandbox() -> None:
    assert subscription_state(_one(SOON, is_sandbox=True), NOW).is_sandbox is True


@pytest.mark.parametrize(
    "fields", [{"store": "promotional"}, {"period_type": "prepaid"}]
)
def test_what_nobody_charges_again_does_not_renew(fields: dict[str, Any]) -> None:
    assert subscription_state(_one(SOON, **fields), NOW).will_renew is False


@pytest.mark.parametrize("product", [None, "missing"])
def test_an_entitlement_without_its_purchase(product: str | None) -> None:
    info = _info({"pro": {"expires_date": SOON, "product_identifier": product}})
    state = subscription_state(info, NOW)
    assert state.is_active is True
    assert state.product_id == product
    assert state.will_renew is None
    assert state.is_sandbox is None
    assert state.is_trial is False


def test_a_one_off_purchase_with_an_end_does_not_renew() -> None:
    info = _info(
        {"pro": {"expires_date": SOON, "product_identifier": "pass"}},
        non_subscriptions={"pass": [{"is_sandbox": True}]},
    )
    state = subscription_state(info, NOW)
    assert (state.will_renew, state.is_sandbox) == (False, True)


def test_the_instant_must_be_aware() -> None:
    with pytest.raises(ValueError, match="timezone"):
        subscription_state(_one(SOON), datetime(2026, 6, 15))


def test_any_timezone_is_the_same_instant() -> None:
    brt = timezone(timedelta(hours=-3))
    info = _one(SOON)
    assert subscription_state(info, SOON_AT.astimezone(brt)).is_active is False


def test_a_date_without_an_offset_is_utc() -> None:
    state = subscription_state(_one("2026-06-20T00:00:00"), NOW)
    assert state.expires_at == SOON_AT
