"""The schema base shared by the provider-agnostic contracts."""

from __future__ import annotations

from pydantic import ConfigDict
from tempest_common.schemas import BaseSchema


class EnumSafeSchema(BaseSchema):
    """A :class:`BaseSchema` that keeps enum members as enum members.

    ``BaseSchema`` sets ``use_enum_values=True``, which stores the *value*
    instead of the member. A field annotated ``PaymentStatusEnum`` would then
    hold a plain ``str`` at runtime while the type-checker still reads it
    as the enum, so ``charge.status is PaymentStatusEnum.PAID`` is always
    ``False`` — silently, on every charge. ``BaseStrEnum`` mixes in ``str``,
    so ``==`` keeps working either way, which is exactly what makes the
    defect survive review.

    The same trap is why
    :class:`~tempest_integrations.payment.openpix.OpenPixWebhookEvent`
    is a dataclass. Here the schemas are wire DTOs a service serializes in a
    response, so the fix is to keep Pydantic and turn the flag off:
    ``model_dump(mode="json")`` still renders ``"paid"``.

    Attributes:
        model_config (ConfigDict): ``BaseSchema``'s configuration with
            ``use_enum_values`` disabled.
    """

    model_config = ConfigDict(
        extra="ignore",
        from_attributes=True,
        use_enum_values=False,
        str_strip_whitespace=True,
        validate_assignment=True,
        arbitrary_types_allowed=True,
    )
