"""Build optimization entry points delegating directly to the AI CalculatorAgent."""

from __future__ import annotations

from collections.abc import Iterator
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


def stream_optimal_build(
    *,
    budget_pln: Decimal,
    use_case: str = "gaming",
    priorities: dict | None = None,
    llm_client: LLMClient | None = None,
) -> Iterator[dict[str, Any]]:
    """Stream live Gemini thinking steps and final build proposal from CalculatorAgent."""
    agent = CalculatorAgent(llm_client=llm_client)
    return agent.propose_stream(
        budget_pln=budget_pln,
        use_case=use_case,
        priorities=priorities,
    )
