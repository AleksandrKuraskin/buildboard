"""Domain services for user accounts, including affiliate commission splits and token rewards."""

from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import F

from accounts.models import CommissionRecord, User
from notifications.services import notify_user
from parts.models import ReflinkClick

DEFAULT_CREATOR_SHARE_RATE = Decimal("0.2000")  # 20% to build creator, 80% retained by platform
DEFAULT_TOKENS_PER_PLN = Decimal("10.00")  # Optional on-site token conversion rate


@transaction.atomic
def record_commission_from_click(
    *,
    tracking_token: str,
    gross_amount_pln: Decimal,
    creator_share_rate: Decimal = DEFAULT_CREATOR_SHARE_RATE,
    award_as_tokens: bool = False,
    tokens_per_pln: Decimal = DEFAULT_TOKENS_PER_PLN,
    status: str = CommissionRecord.Status.APPROVED,
) -> CommissionRecord | None:
    """Attribute an affiliate conversion back to the exact Build & author via `subid`.

    The platform owner receives `gross_amount_pln` from the affiliate network.
    The build creator receives `creator_share_rate * gross_amount_pln` (either as PLN
    commission balance or converted into on-site tokens), and the platform retains the rest.
    """
    click = (
        ReflinkClick.objects.select_related("reflink", "build", "build_author")
        .filter(tracking_token=tracking_token)
        .first()
    )
    if click is None or click.build_author is None:
        return None

    gross = Decimal(str(gross_amount_pln)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rate = Decimal(str(creator_share_rate))
    creator_share = (gross * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    platform_share = (gross - creator_share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    tokens = (
        (creator_share * Decimal(str(tokens_per_pln))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if award_as_tokens
        else Decimal("0.00")
    )

    record = CommissionRecord.objects.create(
        user=click.build_author,
        build=click.build,
        reflink=click.reflink,
        click=click,
        gross_amount_pln=gross,
        creator_share_rate=rate,
        amount_pln=creator_share,
        platform_amount_pln=platform_share,
        tokens_awarded=tokens,
        status=status,
    )

    if tokens > 0:
        User.objects.filter(pk=click.build_author_id).update(
            tokens_balance=F("tokens_balance") + tokens
        )

    reward_desc = f"{tokens} tokens" if tokens > 0 else f"{creator_share} PLN"
    build_title = click.build.title if click.build else "your build"
    notify_user(
        recipient=click.build_author,
        notification_type="commission",
        title="Commission Earned!",
        message=f"Someone bought a part from '{build_title}'. You earned {reward_desc}.",
        link=f"/builds/{click.build.slug}" if click.build else "",
    )
    return record
