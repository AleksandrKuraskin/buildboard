"""Build optimization service used by the Calculator endpoint and Calculator Agent."""

from decimal import Decimal

from parts.models import Part, PartOffer

USE_CASE_WEIGHTS: dict[str, dict[str, Decimal]] = {
    "gaming": {
        Part.Category.GPU: Decimal("0.38"),
        Part.Category.CPU: Decimal("0.20"),
        Part.Category.MOTHERBOARD: Decimal("0.11"),
        Part.Category.RAM: Decimal("0.08"),
        Part.Category.STORAGE: Decimal("0.08"),
        Part.Category.PSU: Decimal("0.07"),
        Part.Category.CASE: Decimal("0.05"),
        Part.Category.COOLING: Decimal("0.03"),
    },
    "workstation": {
        Part.Category.CPU: Decimal("0.30"),
        Part.Category.GPU: Decimal("0.22"),
        Part.Category.RAM: Decimal("0.15"),
        Part.Category.STORAGE: Decimal("0.11"),
        Part.Category.MOTHERBOARD: Decimal("0.09"),
        Part.Category.PSU: Decimal("0.06"),
        Part.Category.COOLING: Decimal("0.04"),
        Part.Category.CASE: Decimal("0.03"),
    },
    "office": {
        Part.Category.CPU: Decimal("0.32"),
        Part.Category.RAM: Decimal("0.18"),
        Part.Category.STORAGE: Decimal("0.16"),
        Part.Category.MOTHERBOARD: Decimal("0.14"),
        Part.Category.PSU: Decimal("0.10"),
        Part.Category.CASE: Decimal("0.10"),
    },
    "streaming": {
        Part.Category.GPU: Decimal("0.33"),
        Part.Category.CPU: Decimal("0.24"),
        Part.Category.RAM: Decimal("0.11"),
        Part.Category.MOTHERBOARD: Decimal("0.10"),
        Part.Category.STORAGE: Decimal("0.08"),
        Part.Category.PSU: Decimal("0.06"),
        Part.Category.COOLING: Decimal("0.04"),
        Part.Category.CASE: Decimal("0.04"),
    },
    "budget": {
        Part.Category.GPU: Decimal("0.30"),
        Part.Category.CPU: Decimal("0.22"),
        Part.Category.MOTHERBOARD: Decimal("0.13"),
        Part.Category.RAM: Decimal("0.10"),
        Part.Category.STORAGE: Decimal("0.10"),
        Part.Category.PSU: Decimal("0.08"),
        Part.Category.CASE: Decimal("0.07"),
    },
}


def propose_optimal_build(
    *,
    budget_pln: Decimal,
    use_case: str = "gaming",
    priorities: dict | None = None,
) -> dict:
    """Select an optimal set of in-stock parts using live offers and benchmark scores."""
    weights = USE_CASE_WEIGHTS.get(use_case, USE_CASE_WEIGHTS["gaming"])
    selected: list[dict] = []
    total_price = Decimal("0.00")
    total_benchmark = 0.0
    missing_categories: list[str] = []

    for category, weight in weights.items():
        category_budget = budget_pln * weight
        offers = (
            PartOffer.objects.filter(part__category=category, in_stock=True)
            .select_related("part", "retailer", "reflink")
            .order_by("-part__benchmark_score", "price_pln")
        )
        within_slice = offers.filter(price_pln__lte=category_budget).first()
        chosen = within_slice or offers.order_by("price_pln").first()
        if chosen is None:
            missing_categories.append(category)
            continue

        reflink_url = None
        if hasattr(chosen, "reflink") and chosen.reflink.is_valid:
            reflink_url = chosen.reflink.referral_url

        selected.append(
            {
                "category": category,
                "part_id": chosen.part_id,
                "part_name": chosen.part.name,
                "manufacturer": chosen.part.manufacturer,
                "benchmark_score": chosen.part.benchmark_score,
                "retailer": chosen.retailer.name,
                "offer_id": chosen.id,
                "price_pln": str(chosen.price_pln),
                "buy_url": reflink_url or chosen.product_url,
            }
        )
        total_price += chosen.price_pln
        total_benchmark += chosen.part.benchmark_score

    rationale_parts = [
        f"Optimized for '{use_case}' with target budget {budget_pln:.2f} PLN.",
        f"Selected {len(selected)} parts totaling {total_price:.2f} PLN "
        f"(combined benchmark score: {total_benchmark:.1f}).",
    ]
    if total_price > budget_pln:
        rationale_parts.append(
            f"Note: Minimum available market prices exceed target budget by "
            f"{(total_price - budget_pln):.2f} PLN."
        )
    if missing_categories:
        rationale_parts.append(
            f"No in-stock offers found for categories: {', '.join(missing_categories)}."
        )

    return {
        "proposed_parts": selected,
        "total_price_pln": total_price,
        "estimated_benchmark_score": round(total_benchmark, 2),
        "rationale": " ".join(rationale_parts),
    }
