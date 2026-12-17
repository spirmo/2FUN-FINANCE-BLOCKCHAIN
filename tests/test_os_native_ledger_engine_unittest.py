import os
import sqlite3
import tempfile
import unittest

from sqlalchemy import create_engine

from financial_core.twofunc.migrations.create_native_ledger_tables import (
    run_migration,
)

from platform_core.native_ledger.engine import NativeLedgerEngine
from platform_core.native_ledger.contracts import NativeLedgerTransferRequest
from platform_core.native_ledger.contracts import (
    TransferWithFeeRequest,
    DuplicateOperationError,
    InsufficientBalanceError,
)


class NativeLedgerEngineTransferWithFeeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name, "native_ledger.sqlite3"
        )

        setup_engine = create_engine(f"sqlite:///{self.db_path}")
        try:
            with setup_engine.begin() as connection:
                run_migration(connection)
                connection.exec_driver_sql(
                    "INSERT INTO ledger_balances (account, amount) "
                    "VALUES ('alice', '1000')"
                )
        finally:
            setup_engine.dispose()

        self.engine = NativeLedgerEngine.for_database_path(self.db_path)

    def tearDown(self):
        self.engine.close()
        self.temp_dir.cleanup()

    def request(self, operation_id="transfer-fee-001",
                amount=100, fee=10):
        return TransferWithFeeRequest(
            operation_id=operation_id,
            sender="alice",
            recipient="bob",
            amount_base_units=amount,
            fee_recipient="network",
            fee_drika=fee,
            fee_base_units=fee,
            operation_type="COMPUTE",
            resource_units=1,
        )

    def read_rows(self, query, parameters=()):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(query, parameters).fetchall()
        finally:
            connection.close()

    def test_transfer_and_fee_commit_as_one_operation(self):
        result = self.engine.transfer_with_fee(self.request())

        self.assertEqual(result.operation_id, "transfer-fee-001")
        self.assertEqual(
            self.read_rows(
                "SELECT account, amount FROM ledger_balances ORDER BY account"
            ),
            [("alice", "890"), ("bob", "100"), ("network", "10")],
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id, operation_type FROM ledger_operations"),
            [("transfer-fee-001", "TRANSFER")],
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_transfers"),
            [("transfer-fee-001",)],
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_fee_payments"),
            [("transfer-fee-001",)],
        )

    def test_transfer_with_fee_uses_transaction_contract(self):
        with self.engine.transaction() as transaction:
            result = transaction.transfer_with_fee(self.request())
        self.assertEqual(result.operation_id, "transfer-fee-001")
        self.assertEqual(
            self.read_rows(
                "SELECT account, amount FROM ledger_balances ORDER BY account"
            ),
            [("alice", "890"), ("bob", "100"), ("network", "10")],
        )

    def test_duplicate_operation_id_is_rejected(self):
        request = self.request()
        self.engine.transfer_with_fee(request)

        with self.assertRaises(DuplicateOperationError):
            self.engine.transfer_with_fee(request)

        self.assertEqual(
            self.read_rows(
                "SELECT amount FROM ledger_balances WHERE account = 'alice'"
            ),
            [("890",)],
        )
        self.assertEqual(
            self.read_rows("SELECT COUNT(*) FROM ledger_transfers"),
            [(1,)],
        )
        self.assertEqual(
            self.read_rows("SELECT COUNT(*) FROM ledger_fee_payments"),
            [(1,)],
        )

    def test_insufficient_balance_changes_nothing(self):
        with self.assertRaises(InsufficientBalanceError):
            self.engine.transfer_with_fee(
                self.request(amount=1000, fee=10)
            )

        self.assertEqual(
            self.read_rows(
                "SELECT account, amount FROM ledger_balances ORDER BY account"
            ),
            [("alice", "1000")],
        )
        self.assertEqual(
            self.read_rows("SELECT COUNT(*) FROM ledger_operations"),
            [(0,)],
        )

    def test_fee_insert_failure_rolls_back_entire_operation(self):
        connection = sqlite3.connect(self.db_path)
        try:
            connection.execute("""
                CREATE TRIGGER reject_fee_insert
                BEFORE INSERT ON ledger_fee_payments
                BEGIN
                    SELECT RAISE(ABORT, 'forced fee insert failure');
                END
            """)
            connection.commit()
        finally:
            connection.close()

        with self.assertRaises(sqlite3.IntegrityError):
            self.engine.transfer_with_fee(self.request())

        self.assertEqual(
            self.read_rows(
                "SELECT account, amount FROM ledger_balances ORDER BY account"
            ),
            [("alice", "1000")],
        )
        self.assertEqual(
            self.read_rows("SELECT COUNT(*) FROM ledger_operations"),
            [(0,)],
        )
        self.assertEqual(
            self.read_rows("SELECT COUNT(*) FROM ledger_transfers"),
            [(0,)],
        )
        self.assertEqual(
            self.read_rows("SELECT COUNT(*) FROM ledger_fee_payments"),
            [(0,)],
        )


if __name__ == "__main__":
    unittest.main()


class NativeLedgerOrdinaryTransferTests(unittest.TestCase):
    class FakeStorage:
        def __init__(self, balances=None, existing=()):
            self.balances = dict(balances or {})
            self.existing = set(existing)
            self.operations = []
            self.transfers = []

        def operation_exists(self, operation_id):
            return operation_id in self.existing

        def get_balance(self, account):
            return self.balances.get(account, 0)

        def insert_operation(self, operation_id, operation_type="TRANSFER"):
            self.operations.append((operation_id, operation_type))
            self.existing.add(operation_id)

        def insert_transfer(self, operation_id, sender, recipient, amount):
            self.transfers.append((operation_id, sender, recipient, amount))

        def set_balance(self, account, amount):
            self.balances[account] = amount

    def test_engine_executes_ordinary_transfer_and_updates_both_balances(self):
        engine = NativeLedgerEngine()
        storage = self.FakeStorage({"alice": 900, "bob": 100})
        request = NativeLedgerTransferRequest("ordinary-001", "alice", "bob", 250)

        result = engine._transfer(storage, request)

        self.assertEqual(result.operation_id, "ordinary-001")
        self.assertEqual(result.sender_balance_after, 650)
        self.assertEqual(result.recipient_balance_after, 350)
        self.assertEqual(storage.balances, {"alice": 650, "bob": 350})
        self.assertEqual(storage.operations, [("ordinary-001", "TRANSFER")])
        self.assertEqual(
            storage.transfers,
            [("ordinary-001", "alice", "bob", 250)],
        )

    def test_insufficient_balance_does_not_write_operation(self):
        engine = NativeLedgerEngine()
        storage = self.FakeStorage({"alice": 100, "bob": 50})
        request = NativeLedgerTransferRequest("ordinary-002", "alice", "bob", 200)

        with self.assertRaises(ValueError):
            engine._transfer(storage, request)

        self.assertEqual(storage.operations, [])
        self.assertEqual(storage.transfers, [])
        self.assertEqual(storage.balances, {"alice": 100, "bob": 50})


class FinanceAdapterOrdinaryTransferIntegrationTests(unittest.TestCase):
    def setUp(self):
        from platform_core.native_ledger.adapters.finance import FinanceLedgerAdapter

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name, "native_ledger.sqlite3"
        )

        setup_engine = create_engine(f"sqlite:///{self.db_path}")
        try:
            with setup_engine.begin() as connection:
                run_migration(connection)
                connection.exec_driver_sql(
                    "INSERT INTO ledger_balances (account, amount) "
                    "VALUES ('alice', '1000')"
                )
        finally:
            setup_engine.dispose()

        self.engine = NativeLedgerEngine.for_database_path(self.db_path)
        self.adapter = FinanceLedgerAdapter(
            self.engine,
            drika_to_base_units=lambda amount: amount,
        )

    def tearDown(self):
        self.engine.close()
        self.temp_dir.cleanup()

    def read_rows(self, query, parameters=()):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(query, parameters).fetchall()
        finally:
            connection.close()

    def test_adapter_exposes_drika_definition_to_finance(self):
        definition = self.adapter.get_value_unit("DRIKA")

        self.assertIsNotNone(definition)
        self.assertEqual(definition.code, "DRIKA")
        self.assertEqual(definition.canonical_unit_code, "DRIKA")
        self.assertEqual(definition.ratio_numerator, 1)
        self.assertEqual(definition.ratio_denominator, 1)

    def test_adapter_lists_immutable_value_unit_definitions(self):
        definitions = self.adapter.list_value_units()
        codes = {definition.code for definition in definitions}

        self.assertIsInstance(definitions, tuple)
        self.assertTrue(
            {"DRIKA", "2FUNC", "SHIR", "SIGMA_SHIR", "DRIK"}.issubset(codes)
        )

        with self.assertRaises(AttributeError):
            definitions.append(definitions[0])

    def test_adapter_converts_exact_decimal_drika_without_rounding(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from financial_core.twofunc.supply import (
            drika_to_native_units,
            decimal_drika_to_native_units,
        )

        adapter = type(self.adapter)(
            self.engine,
            drika_to_base_units=drika_to_native_units,
            decimal_drika_to_base_units=decimal_drika_to_native_units,
        )
        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        self.assertEqual(
            adapter.convert_value_unit_to_base_units(
                Decimal("0.000000000000005"),
                "DRIKA",
                transaction_time,
                expected_version=1,
            ),
            5000,
        )
    def test_adapter_accepts_native_precision_and_rejects_excess_precision(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from financial_core.twofunc.supply import (
            drika_to_native_units,
            decimal_drika_to_native_units,
        )

        adapter = type(self.adapter)(
            self.engine,
            drika_to_base_units=drika_to_native_units,
            decimal_drika_to_base_units=decimal_drika_to_native_units,
        )
        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        self.assertEqual(
            adapter.convert_value_unit_to_base_units(
                Decimal("0.000000000000001"),
                "DRIKA",
                transaction_time,
                expected_version=1,
            ),
            1000,
        )

        with self.assertRaises(ValueError):
            adapter.convert_value_unit_to_base_units(
                Decimal("0.0000000000000000001"),
                "DRIKA",
                transaction_time,
                expected_version=1,
            )
    def test_adapter_converts_registered_units_exactly(self):
        from datetime import datetime, timezone

        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        self.assertEqual(
            self.adapter.convert_value_unit_to_base_units(
                3, "DRIKA", transaction_time, expected_version=1
            ),
            3,
        )
        self.assertEqual(
            self.adapter.convert_value_unit_to_base_units(
                2, "2FUNC", transaction_time, expected_version=1
            ),
            10000,
        )

    def test_adapter_rejects_invalid_conversion_amounts(self):
        from datetime import datetime, timezone

        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        for amount in (0, -1, True, 1.5):
            with self.subTest(amount=amount):
                with self.assertRaises((TypeError, ValueError)):
                    self.adapter.convert_value_unit_to_base_units(
                        amount, "DRIKA", transaction_time
                    )

    def test_adapter_rejects_unknown_unit_and_wrong_version(self):
        from datetime import datetime, timezone

        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        with self.assertRaises(KeyError):
            self.adapter.convert_value_unit_to_base_units(
                1, "UNKNOWN", transaction_time
            )

        with self.assertRaises(ValueError):
            self.adapter.convert_value_unit_to_base_units(
                1, "DRIKA", transaction_time, expected_version=99
            )

    def test_adapter_rejects_naive_transaction_time(self):
        from datetime import datetime

        with self.assertRaises(ValueError):
            self.adapter.convert_value_unit_to_base_units(
                1, "DRIKA", datetime(2026, 12, 14)
            )

    def test_fractional_unit_ratio_converts_exactly_without_rounding(self):
        from datetime import datetime, timezone
        from platform_core.native_ledger.value_unit_registry import (
            ValueUnitDefinition,
            ValueUnitRegistry,
        )
        from platform_core.native_ledger.adapters.finance import FinanceLedgerAdapter

        registry = ValueUnitRegistry((
            ValueUnitDefinition("DRIKA", "Drika", "DRIKA", 1),
            ValueUnitDefinition("TEST_3_2", "Test 3/2", "DRIKA", 3, 2),
        ))
        adapter = FinanceLedgerAdapter(
            self.engine,
            drika_to_base_units=lambda amount: amount,
            value_unit_registry=registry,
        )

        result = adapter.convert_value_unit_to_base_units(
            2,
            "TEST_3_2",
            datetime(2026, 12, 14, tzinfo=timezone.utc),
            expected_version=1,
        )
        self.assertEqual(result, 3)

    def test_non_integral_unit_conversion_is_rejected_without_ledger_changes(self):
        from datetime import datetime, timezone
        from platform_core.native_ledger.value_unit_registry import (
            ValueUnitDefinition,
            ValueUnitRegistry,
        )
        from platform_core.native_ledger.adapters.finance import FinanceLedgerAdapter

        registry = ValueUnitRegistry((
            ValueUnitDefinition("DRIKA", "Drika", "DRIKA", 1),
            ValueUnitDefinition("TEST_1_2", "Test 1/2", "DRIKA", 1, 2),
        ))
        adapter = FinanceLedgerAdapter(
            self.engine,
            drika_to_base_units=lambda amount: amount,
            value_unit_registry=registry,
        )

        balances_before = self.read_rows(
            "SELECT account, amount FROM ledger_balances ORDER BY account"
        )
        operations_before = self.read_rows(
            "SELECT tx_id FROM ledger_operations ORDER BY tx_id"
        )
        transfers_before = self.read_rows(
            "SELECT tx_id FROM ledger_transfers ORDER BY tx_id"
        )
        issuances_before = self.read_rows(
            "SELECT tx_id FROM ledger_issuances ORDER BY tx_id"
        )

        with self.assertRaises(ValueError):
            adapter.convert_value_unit_to_base_units(
                1,
                "TEST_1_2",
                datetime(2026, 12, 14, tzinfo=timezone.utc),
                expected_version=1,
            )

        self.assertEqual(
            self.read_rows(
                "SELECT account, amount FROM ledger_balances ORDER BY account"
            ),
            balances_before,
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_operations ORDER BY tx_id"),
            operations_before,
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_transfers ORDER BY tx_id"),
            transfers_before,
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_issuances ORDER BY tx_id"),
            issuances_before,
        )

    def test_adapter_transfer_commits_through_engine_to_sqlite(self):
        from types import SimpleNamespace

        request = SimpleNamespace(
            tx_id="adapter-transfer-001",
            sender="alice",
            recipient="bob",
            amount=250,
        )

        result = self.adapter.transfer(request)

        self.assertEqual(result.operation_id, "adapter-transfer-001")
        self.assertEqual(
            self.read_rows(
                "SELECT account, amount FROM ledger_balances ORDER BY account"
            ),
            [("alice", "750"), ("bob", "250")],
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_operations"),
            [("adapter-transfer-001",)],
        )
        self.assertEqual(
            self.read_rows("SELECT tx_id FROM ledger_transfers"),
            [("adapter-transfer-001",)],
        )
