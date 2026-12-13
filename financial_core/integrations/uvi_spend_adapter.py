"""Executable SPEND adapter for the existing 2FUN-OS UVI."""

from financial_core.contracts.uvi import (
    UVIValueRequest,
    UVIValueResult,
)
from platform_core.universal_value.ledger.value_ledger import ValueLedger


class UVISpendAdapter:
    """Execute SPEND atomically through the authoritative UVI ledger."""

    def __init__(self, ledger: ValueLedger):
        self._ledger = ledger

    def process(self, request: UVIValueRequest) -> UVIValueResult:
        """Record a validated, atomic and idempotent SPEND operation."""
        result = self._ledger.execute_spend(
            operation_id=request.operation_id,
            user_id=request.user_id,
            amount=request.amount,
            currency=request.unit,
            metadata=dict(request.metadata),
        )

        return UVIValueResult(
            operation_id=request.operation_id,
            status="RECORDED",
            recorded=True,
            metadata={
                "authority": "EXISTING_UVI",
                "transaction_id": result["transaction_id"],
                "unit": request.unit,
                "replayed": result["replayed"],
            },
        )
