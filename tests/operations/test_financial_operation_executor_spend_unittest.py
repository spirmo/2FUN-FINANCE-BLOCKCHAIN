import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from financial_core.contracts.operation import FinancialOperationRequest
from financial_core.operations.executor import FinancialOperationExecutor
from platform_core.universal_value.ledger.value_ledger import ValueLedger


class FinancialOperationExecutorSpendTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "uvi_spend_test.sqlite3"

        with sqlite3.connect(self.db_path) as connection:
            connection.execute("""
                CREATE TABLE uvi_ledger_entries (
                    transaction_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    transaction_type TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                )
            """)

        self.ledger = ValueLedger(db_path=self.db_path)
        self.ledger.record(
            transaction_id="seed-001",
            event_id="seed-event-001",
            user_id="ALICE",
            amount=Decimal("10"),
            currency="Drika",
            transaction_type="CREDIT",
        )
        self.executor = FinancialOperationExecutor(self.ledger)

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def make_request(
        operation_id="spend-001",
        amount="3",
        operation_type="SPEND",
    ):
        return FinancialOperationRequest(
            operation_id=operation_id,
            operation_type=operation_type,
            user_id="ALICE",
            amount=amount,
            unit="Drika",
        )

    def ledger_entry_count(self):
        with sqlite3.connect(self.db_path) as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM uvi_ledger_entries"
            ).fetchone()[0]

    def test_executor_records_spend_in_authoritative_uvi_ledger(self):
        result = self.executor.execute(self.make_request())

        self.assertEqual(result.status, "EXECUTED")
        self.assertTrue(result.value_recorded)
        self.assertFalse(result.settlement_required)
        self.assertEqual(result.metadata["authority"], "EXISTING_UVI")
        self.assertEqual(result.metadata["operation_type"], "SPEND")
        self.assertTrue(result.metadata["transaction_id"])
        self.assertEqual(
            self.ledger.balance("ALICE", "Drika"),
            Decimal("7"),
        )
        self.assertEqual(self.ledger_entry_count(), 2)

    def test_repeated_executor_request_does_not_debit_twice(self):
        first = self.executor.execute(self.make_request())
        second = self.executor.execute(self.make_request())

        self.assertEqual(
            first.metadata["transaction_id"],
            second.metadata["transaction_id"],
        )
        self.assertEqual(
            self.ledger.balance("ALICE", "Drika"),
            Decimal("7"),
        )
        self.assertEqual(self.ledger_entry_count(), 2)

    def test_insufficient_balance_does_not_record_spend(self):
        with self.assertRaises(ValueError):
            self.executor.execute(self.make_request(amount="11"))

        self.assertEqual(
            self.ledger.balance("ALICE", "Drika"),
            Decimal("10"),
        )
        self.assertEqual(self.ledger_entry_count(), 1)

    def test_unsupported_operation_does_not_change_ledger(self):
        with self.assertRaisesRegex(
            ValueError, "Execution not implemented"
        ):
            self.executor.execute(
                self.make_request(operation_type="TRANSFER")
            )

        self.assertEqual(
            self.ledger.balance("ALICE", "Drika"),
            Decimal("10"),
        )
        self.assertEqual(self.ledger_entry_count(), 1)


if __name__ == "__main__":
    unittest.main()
