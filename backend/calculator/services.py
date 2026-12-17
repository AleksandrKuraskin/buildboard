"""Build optimization entry point delegating directly to the AI CalculatorAgent."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from agents.llm import LLMClient
from agents.services import CalculatorAgent


def propose_optimal_build(
    *,
    budget_pln: Decimal,
    use_case: str = "gaming",
    priorities: dict | None = None,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """Invoke the AI CalculatorAgent to propose an optimal, compatible PC build."""
    agent = CalculatorAgent(llm_client=llm_client)
    return agent.propose(
        budget_pln=budget_pln,
        use_case=use_case,
        priorities=priorities,
    )
