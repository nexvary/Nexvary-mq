"""Explicitly enabled local fixture adapter and its guarded dispatch path."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from .budget import Attempt, BudgetError, GatewayAccess, Ledger, Receipt, Scope, Usage, audit

LOCAL_SCOPE = Scope("local-project", "local-session")
Scenario = Literal["success", "retry", "fallback", "missing_usage", "disconnect", "overrun"]


@dataclass(frozen=True)
class Route:
    name: str
    tariff: str
    ceiling: int


PRIMARY = Route("local-primary", "fixture-v1", 10)
SECONDARY = Route("local-secondary", "fixture-v1", 7)


@dataclass(frozen=True)
class LocalResult:
    usage: Usage | None
    retryable: bool = False


class FixtureProvider(Protocol):
    def send(self, attempt: Attempt, scenario: Scenario) -> LocalResult: ...


class LocalProvider:
    """Deterministic usage reports. Performs no I/O and holds no credentials."""

    def send(self, attempt: Attempt, scenario: Scenario) -> LocalResult:
        if scenario == "disconnect":
            raise TimeoutError
        if scenario == "missing_usage" or (scenario == "fallback" and attempt.ordinal == 1):
            return LocalResult(None, retryable=scenario == "fallback")
        retryable = scenario == "retry" and attempt.ordinal == 1
        actual = 0 if retryable else 13 if scenario == "overrun" else 6
        event_id = "/".join(map(str, attempt.key))
        return LocalResult(Usage(event_id, actual, "local-fixture-meter"), retryable)


@dataclass(frozen=True)
class DispatchReceipt:
    ordinal: int
    receipt: Receipt


class LocalGateway:
    def __init__(self, ledger: Ledger, provider: FixtureProvider):
        self.ledger = ledger
        self.provider = provider

    def dispatch(
        self, request_id: UUID, scenario: Scenario, *, access: GatewayAccess | None = None,
    ) -> DispatchReceipt:
        routes = {
            "retry": (PRIMARY, PRIMARY),
            "fallback": (PRIMARY, SECONDARY),
        }.get(scenario, (PRIMARY,))
        for ordinal, route in enumerate(routes, start=1):
            attempt = Attempt(
                access.scope if access is not None else LOCAL_SCOPE, str(request_id), ordinal, scenario,
                route.name, route.tariff, route.ceiling,
            )
            receipt, should_continue = self._dispatch_attempt(attempt, scenario, access)
            if not should_continue:
                break
        return DispatchReceipt(ordinal, receipt)

    def _dispatch_attempt(
        self, attempt: Attempt, scenario: Scenario, access: GatewayAccess | None,
    ) -> tuple[Receipt, bool]:
        try:
            if access is None:
                receipt = self.ledger.reserve(attempt)
                audit(attempt, receipt.state, receipt.actual)
                if receipt.state != "reserved":
                    return receipt, False
                claimed, receipt = self.ledger.claim(attempt)
            else:
                claimed, receipt = self.ledger.admit(attempt, access)
            if not claimed:
                return receipt, False
            audit(attempt, "dispatch_intent")

            try:
                result = self.provider.send(attempt, scenario)
            except TimeoutError:
                audit(attempt, "pending_usage")
                return receipt, False

            if result.usage is None:
                audit(attempt, "pending_usage")
            else:
                receipt = self.ledger.settle(attempt, result.usage)
                decision = "overrun" if result.usage.actual > attempt.ceiling else "settled"
                audit(attempt, decision, receipt.actual)
            return receipt, result.retryable
        except BudgetError as exc:
            audit(attempt, exc.reason)
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize a private local provider ledger.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--project-cents", type=int, required=True)
    parser.add_argument("--session-cents", type=int, required=True)
    args = parser.parse_args()
    try:
        Ledger(args.path).initialize(
            LOCAL_SCOPE, daily_limit=args.project_cents, lifetime_limit=args.session_cents,
        )
    except (ValueError, BudgetError) as exc:
        parser.exit(1, f"Ledger initialization failed: {exc}\n")


if __name__ == "__main__":
    main()
