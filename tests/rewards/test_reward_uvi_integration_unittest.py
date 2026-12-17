"""Integration tests for RewardExecutor with the real OS UVI ledger."""

import sqlite3
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from financial_core.contracts.reward_execution import RewardExecutionRequest
from financial_core.idempotency.generic_sqlite_store import (
    GenericSQLiteIdempotencyStore,
)
from financial_core.integrations.uvi_earn_adapter import UVIEarnAdapter
from financial_core.profiles.daily_profile import DailyProfileStore
from financial_core.rewards.executor import RewardExecutor

from platform_core.universal_value.ledger.value_ledger import ValueLedger


class FakeIntegrityProvider:
    """Capture integrity input for focused provenance assertions."""

    def __init__(self):
        self.requests = []

    def generate(self, request):
        self.requests.append(request)
        return SimpleNamespace(
            hash_value=f"test-integrity-{request.operation_id}"
        )




class FakeApprovedValuationProvider:
    """Test-only approved valuation; never used by production code."""

    def get_value(self, request):
        from financial_core.contracts.valuation import ValuationResult

        return ValuationResult(
            asset=request.asset,
            quote_asset=request.quote_asset,
            price="1",
            timestamp=request.timestamp,
            source="APPROVED_BASE_PRICE_POLICY",
            verified=True,
            metadata={
                "policy_id": "2FUNC_BASE_PRICE_PRE_LISTING",
                "policy_version": "1.0.0",
                "base_price_numerator": "CONFIDENTIAL_SENTINEL",
                "base_price_denominator": "CONFIDENTIAL_SENTINEL",
                "confidential": True,
                "public_disclosure": False,
            },
        )

class RewardRealUVIIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)

        self.uvi_db = root / "uvi.sqlite3"
        with sqlite3.connect(self.uvi_db) as connection:
            connection.execute(
                """
                CREATE TABLE uvi_ledger_entries (
                    transaction_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    transaction_type TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )

        self.ledger = ValueLedger(db_path=self.uvi_db)
        self.uvi_adapter = UVIEarnAdapter(self.ledger)

        self.profile = DailyProfileStore(root / "profile.sqlite3")
        self.idempotency = GenericSQLiteIdempotencyStore(
            root / "idempotency.sqlite3"
        )

        self.executor = RewardExecutor(
            valuation_provider=FakeApprovedValuationProvider(),
            uvi_adapter=self.uvi_adapter,
            idempotency_store=self.idempotency,
            integrity_provider=FakeIntegrityProvider(),
            profile_store=self.profile,
            activity_date_provider=lambda: date(2026, 10, 16),
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_request(self):
        return RewardExecutionRequest(
            operation_id="reward-uvi-001",
            user_id="user-uvi-001",
            base_reward=Decimal("100"),
            reference_price=Decimal("0"),
            current_price=Decimal("0"),
            reward_unit="POINT",
            valuation_asset="2FUNC",
            quote_asset="USD",
            metadata={"integration_test": True},
        )

    def test_reward_records_once_in_real_uvi_and_replays_idempotently(self):
        request = self.make_request()

        first = self.executor.execute(request)

        self.assertEqual(first.status, "RECORDED")
        self.assertFalse(hasattr(first, "reference_price"))
        self.assertFalse(hasattr(first, "current_price"))
        self.assertEqual(first.metadata, {"integrity_verified": False})
        self.assertFalse(first.idempotent)
        self.assertEqual(first.adjusted_reward, Decimal("100"))

        entries = self.ledger.all_entries()
        self.assertEqual(len(entries), 1)

        entry = entries[0]
        self.assertEqual(entry.event_id, request.operation_id)
        self.assertEqual(entry.user_id, request.user_id)
        self.assertEqual(Decimal(str(entry.amount)), Decimal("100"))
        self.assertEqual(entry.transaction_type, "EARN")
        self.assertEqual(entry.transaction_id, first.uvi_transaction_id)

        entry_metadata = dict(entry.metadata or {})

        self.assertEqual(len(self.executor._integrity_provider.requests), 1)
        integrity_payload = dict(
            self.executor._integrity_provider.requests[0].payload
        )

        expected_provenance = {
            "valuation_source": "APPROVED_BASE_PRICE_POLICY",
            "valuation_timestamp": entry_metadata["valuation_timestamp"],
            "valuation_verified": True,
            "valuation_policy_id": "2FUNC_BASE_PRICE_PRE_LISTING",
            "valuation_policy_version": "1.0.0",
        }
        for key, value in expected_provenance.items():
            self.assertEqual(integrity_payload.get(key), value)

        for forbidden_key in (
            "valuation_metadata",
            "base_price_numerator",
            "base_price_denominator",
            "reference_price",
            "current_price",
            "adjustment_factor",
        ):
            self.assertNotIn(forbidden_key, entry_metadata)

        self.assertNotIn("valuation_metadata", integrity_payload)
        self.assertNotIn("base_price_numerator", integrity_payload)
        self.assertNotIn("base_price_denominator", integrity_payload)
        self.assertNotIn("CONFIDENTIAL_SENTINEL", repr(integrity_payload))

        self.assertEqual(
            entry_metadata.get("financial_core_operation_id"),
            request.operation_id,
        )
        self.assertEqual(
            entry_metadata.get("valuation_source"),
            "APPROVED_BASE_PRICE_POLICY",
        )
        self.assertIsInstance(
            entry_metadata.get("valuation_timestamp"), str
        )
        self.assertTrue(entry_metadata["valuation_timestamp"].strip())
        self.assertIs(entry_metadata.get("valuation_verified"), True)
        self.assertEqual(
            entry_metadata.get("valuation_policy_id"),
            "2FUNC_BASE_PRICE_PRE_LISTING",
        )
        self.assertEqual(
            entry_metadata.get("valuation_policy_version"),
            "1.0.0",
        )
        for forbidden_key in (
            "valuation_metadata",
            "reference_price",
            "current_price",
            "adjustment_factor",
        ):
            self.assertNotIn(forbidden_key, entry_metadata)

        summary = self.profile.daily_summary(
            request.user_id,
            date(2026, 10, 16),
        )
        self.assertEqual(summary["activity_count"], 1)
        self.assertEqual(
            Decimal(summary["daily_base_points"]),
            Decimal("100"),
        )
        self.assertEqual(
            Decimal(summary["daily_value_points"]),
            Decimal("100"),
        )

        second = self.executor.execute(request)

        self.assertTrue(second.idempotent)
        self.assertFalse(hasattr(second, "reference_price"))
        self.assertFalse(hasattr(second, "current_price"))
        self.assertEqual(second.metadata, {"integrity_verified": False})
        self.assertEqual(
            second.uvi_transaction_id,
            first.uvi_transaction_id,
        )
        self.assertEqual(len(self.ledger.all_entries()), 1)

        replay_summary = self.profile.daily_summary(
            request.user_id,
            date(2026, 10, 16),
        )
        self.assertEqual(replay_summary["activity_count"], 1)
        self.assertEqual(
            Decimal(self.profile.lifetime_base_points(request.user_id)),
            Decimal("100"),
        )


if __name__ == "__main__":
    unittest.main()
