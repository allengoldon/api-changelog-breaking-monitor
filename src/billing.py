"""Pay-Per-Event (PPE) billing adapter supporting Apify SDK and deterministic local testing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

DEFAULT_EVENT_PRICES_USD: dict[str, float] = {
    "apify-actor-start": 0.005,
    "openapi-spec-diff": 0.010,
    "changelog-target-checked": 0.005,
    "breaking-change-alert": 0.002,
}


@dataclass
class ChargeEventRecord:
    event_name: str
    count: int
    unit_price_usd: float
    charged_usd: float
    limit_reached: bool = False


@dataclass
class ChargeSummary:
    total_events: int
    estimated_gross_usd: float
    counts_by_event: dict[str, int] = field(default_factory=dict)
    limit_reached: bool = False


class BillingMeter:
    """Per-unit PPE charge meter respecting Apify budget limits."""

    def __init__(
        self,
        *,
        charge_fn: Callable[[str, int], Awaitable[Any]] | None = None,
        price_table: dict[str, float] | None = None,
        max_charge_usd: float | None = None,
    ) -> None:
        self._charge_fn = charge_fn
        self._prices = dict(price_table or DEFAULT_EVENT_PRICES_USD)
        self._max_charge_usd = max_charge_usd
        self.records: list[ChargeEventRecord] = []
        self.limit_reached = False

    @property
    def total_charged_usd(self) -> float:
        return round(sum(r.charged_usd for r in self.records), 6)

    async def charge(self, event_name: str, count: int = 1) -> bool:
        """Issue a billable PPE event. Returns False if budget limit has been reached."""
        if count <= 0:
            return True
        if self.limit_reached:
            return False

        unit_price = self._prices.get(event_name, 0.0)
        projected = self.total_charged_usd + unit_price * count
        if self._max_charge_usd is not None and projected > self._max_charge_usd + 1e-9:
            self.limit_reached = True
            return False

        if self._charge_fn is not None:
            result = await self._charge_fn(event_name, count)
            if getattr(result, "event_charge_limit_reached", False):
                self.limit_reached = True

        self.records.append(
            ChargeEventRecord(
                event_name=event_name,
                count=count,
                unit_price_usd=unit_price,
                charged_usd=round(unit_price * count, 6),
                limit_reached=self.limit_reached,
            )
        )
        return not self.limit_reached

    def summary(self) -> ChargeSummary:
        counts: dict[str, int] = {}
        total_events = 0
        for rec in self.records:
            counts[rec.event_name] = counts.get(rec.event_name, 0) + rec.count
            total_events += rec.count
        return ChargeSummary(
            total_events=total_events,
            estimated_gross_usd=round(self.total_charged_usd, 6),
            counts_by_event=counts,
            limit_reached=self.limit_reached,
        )
