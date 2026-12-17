
"""Persistence tests for the SQLite-backed native 2FUNC ledger."""

import os
import tempfile
from decimal import Decimal
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine

from financial_core.twofunc.migrations.create_native_ledger_tables import (
    run_migration as run_native_ledger_migration,
)
from financial_core.blockchain.fee_policy import FeePolicy
from financial_core.blockchain.native_ledger import (
    DuplicateTransaction,
    LedgerError,
    Transfer,
)
from financial_core.blockchain.persistent_native_ledger import (
    SQLiteNativeLedger,
)
from financial_core.twofunc.supply import (
    drika_to_native_units,
)


class PersistentNativeLedgerTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name,
            "twofunc_ledger.sqlite3",
        )

        engine = create_engine(f"sqlite:///{self.db_path}")
        try:
            with engine.begin() as connection:
                run_native_ledger_migration(connection)
        finally:
            engine.dispose()

        self.ledger = SQLiteNativeLedger(
            self.db_path,
            initial_balances={
                "alice": drika_to_native_units(100),
            },
        )

    def tearDown(self):
        if getattr(self, "ledger", None) is not None:
            self.ledger.close()
        self.temp_dir.cleanup()

    def reopen(self):
        self.ledger.close()
        self.ledger = SQLiteNativeLedger(self.db_path)

    def test_wrong_rule_version_has_no_persistent_financial_side_effects(self):
        from platform_core.native_ledger.value_unit_registry import (
            ValueUnitDefinition,
            ValueUnitRegistry,
        )

        registry = ValueUnitRegistry((
            ValueUnitDefinition("DRIKA", "Drika", "DRIKA", 1),
            ValueUnitDefinition(
                "TEST_UNIT", "Test Unit", "DRIKA", 2,
                rule_version=2,
            ),
        ))

        self.ledger.close()
        with patch(
            "platform_core.native_ledger.adapters.finance.default_value_unit_registry",
            return_value=registry,
        ):
            self.ledger = SQLiteNativeLedger(self.db_path)

        alice_before = self.ledger.balance_of("alice")
        bob_before = self.ledger.balance_of("bob")
        supply_before = self.ledger.issued_supply

        from datetime import datetime, timezone
        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        with self.assertRaises(ValueError):
            self.ledger.issue_to_unit(
                "wrong-version-issue",
                "bob",
                2,
                "TEST_UNIT",
                transaction_time=transaction_time,
                expected_version=1,
            )

        with self.assertRaises(ValueError):
            self.ledger.transfer_in_unit(
                "wrong-version-transfer",
                "alice",
                "bob",
                2,
                "TEST_UNIT",
                transaction_time=transaction_time,
                expected_version=1,
            )

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertIsNone(self.ledger.issuance_for("wrong-version-issue"))
        self.assertFalse(self.ledger.transaction_exists("wrong-version-issue"))
        self.assertFalse(self.ledger.transaction_exists("wrong-version-transfer"))

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists("wrong-version-issue"))
        self.assertFalse(self.ledger.transaction_exists("wrong-version-transfer"))

    def test_decimal_unit_issuance_survives_restart(self):
        from datetime import datetime, timezone

        amount = Decimal("0.000000000000005")
        record = self.ledger.issue_to_unit(
            "decimal-unit-issue-001",
            "bob",
            amount,
            "DRIKA",
            transaction_time=datetime(2026, 12, 14, tzinfo=timezone.utc),
            expected_version=1,
        )

        self.assertEqual(record.amount, 5000)
        self.assertEqual(record.requested_value, str(amount))
        self.assertEqual(record.requested_unit_code, "DRIKA")

        self.reopen()

        restored = self.ledger.issuance_for("decimal-unit-issue-001")
        self.assertEqual(restored.amount, 5000)
        self.assertEqual(restored.requested_value, str(amount))
        self.assertEqual(restored.requested_unit_code, "DRIKA")

    def test_decimal_unit_transfer_survives_restart(self):
        from datetime import datetime, timezone

        amount = Decimal("0.000000000000005")
        alice_before = self.ledger.balance_of("alice")
        bob_before = self.ledger.balance_of("bob")

        record = self.ledger.transfer_in_unit(
            "decimal-unit-transfer-001",
            "alice",
            "bob",
            amount,
            "DRIKA",
            transaction_time=datetime(2026, 12, 14, tzinfo=timezone.utc),
            expected_version=1,
        )

        self.assertEqual(record.amount, 5000)
        self.assertEqual(record.requested_value, str(amount))
        self.assertEqual(record.requested_unit_code, "DRIKA")
        self.assertEqual(self.ledger.balance_of("alice"), alice_before - 5000)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before + 5000)

        self.reopen()

        restored = self.ledger._transactions["decimal-unit-transfer-001"]
        self.assertEqual(restored.amount, 5000)
        self.assertEqual(restored.requested_value, str(amount))
        self.assertEqual(restored.requested_unit_code, "DRIKA")
        self.assertEqual(self.ledger.balance_of("alice"), alice_before - 5000)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before + 5000)

    def test_unit_issuance_metadata_survives_restart(self):
        from datetime import datetime, timezone

        record = self.ledger.issue_to_unit(
            "unit-issue-001",
            "bob",
            2,
            "2FUNC",
            transaction_time=datetime(2026, 12, 14, tzinfo=timezone.utc),
            expected_version=1,
        )

        expected_amount = drika_to_native_units(10000)
        self.assertEqual(record.amount, expected_amount)
        self.assertEqual(record.requested_value, "2")
        self.assertEqual(record.requested_unit_code, "2FUNC")

        self.reopen()

        restored = self.ledger.issuance_for("unit-issue-001")
        self.assertEqual(restored.amount, expected_amount)
        self.assertEqual(restored.requested_value, "2")
        self.assertEqual(restored.requested_unit_code, "2FUNC")

    def test_unit_transfer_metadata_survives_restart(self):
        from datetime import datetime, timezone

        record = self.ledger.transfer_in_unit(
            "unit-transfer-001",
            "alice",
            "bob",
            3,
            "DRIKA",
            transaction_time=datetime(2026, 12, 14, tzinfo=timezone.utc),
            expected_version=1,
        )

        expected_amount = drika_to_native_units(3)
        self.assertEqual(record.amount, expected_amount)
        self.assertEqual(record.requested_value, "3")
        self.assertEqual(record.requested_unit_code, "DRIKA")

        self.reopen()

        restored = self.ledger._transactions["unit-transfer-001"]
        self.assertEqual(restored.amount, expected_amount)
        self.assertEqual(restored.requested_value, "3")
        self.assertEqual(restored.requested_unit_code, "DRIKA")

    def test_invalid_unit_conversion_has_no_financial_side_effects(self):
        from datetime import datetime, timezone

        alice_before = self.ledger.balance_of("alice")
        supply_before = self.ledger.issued_supply
        bob_before = self.ledger.balance_of("bob")
        transaction_time = datetime(2026, 12, 14, tzinfo=timezone.utc)

        with self.assertRaises(KeyError):
            self.ledger.issue_to_unit(
                "invalid-unit-issue",
                "bob",
                1,
                "UNKNOWN",
                transaction_time=transaction_time,
            )

        with self.assertRaises(KeyError):
            self.ledger.transfer_in_unit(
                "invalid-unit-transfer",
                "alice",
                "bob",
                1,
                "UNKNOWN",
                transaction_time=transaction_time,
            )

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertIsNone(self.ledger.issuance_for("invalid-unit-issue"))
        self.assertFalse(self.ledger.transaction_exists("invalid-unit-issue"))
        self.assertFalse(self.ledger.transaction_exists("invalid-unit-transfer"))

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists("invalid-unit-issue"))
        self.assertFalse(self.ledger.transaction_exists("invalid-unit-transfer"))

    def test_initial_balances_survive_restart(self):
        expected = drika_to_native_units(100)

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), expected)
        self.assertEqual(self.ledger.issued_supply, expected)
        self.assertEqual(self.ledger.total_balances, expected)

    def test_issuance_survives_restart(self):
        amount = drika_to_native_units(5)

        record = self.ledger.issue_to(
            "issue-001",
            "bob",
            amount,
        )

        self.reopen()

        self.assertEqual(self.ledger.balance_of("bob"), amount)
        self.assertEqual(self.ledger.issuance_for("issue-001"), record)
        self.assertEqual(
            self.ledger.issued_supply,
            drika_to_native_units(105),
        )

    def test_duplicate_issuance_is_rejected_after_restart(self):
        amount = drika_to_native_units(5)
        self.ledger.issue_to("issue-002", "bob", amount)

        self.reopen()

        with self.assertRaises(DuplicateTransaction):
            self.ledger.issue_to("issue-002", "carol", amount)

        self.assertEqual(self.ledger.balance_of("carol"), 0)
        self.assertEqual(self.ledger.balance_of("bob"), amount)

    def test_transfer_survives_restart(self):
        tx = Transfer(
            "transfer-001",
            "alice",
            "bob",
            drika_to_native_units(20),
        )

        self.ledger.transfer(tx)

        self.reopen()

        self.assertEqual(
            self.ledger.balance_of("alice"),
            drika_to_native_units(80),
        )
        self.assertEqual(
            self.ledger.balance_of("bob"),
            drika_to_native_units(20),
        )
        self.assertTrue(self.ledger.transaction_exists("transfer-001"))

    def test_duplicate_transfer_is_rejected_after_restart(self):
        tx = Transfer(
            "transfer-002",
            "alice",
            "bob",
            drika_to_native_units(10),
        )

        first_result = self.ledger.transfer(tx)

        self.reopen()

        replay_result = self.ledger.transfer(tx)
        self.assertEqual(replay_result, first_result)

        self.assertEqual(
            self.ledger.balance_of("alice"),
            drika_to_native_units(90),
        )
        self.assertEqual(
            self.ledger.balance_of("bob"),
            drika_to_native_units(10),
        )

    def test_fee_payment_survives_restart(self):
        quote = FeePolicy(
            base_fee_drika={"TRANSFER": 2},
            price_per_resource_unit_drika=1,
            max_fee_drika=100,
        ).quote(
            operation_type="TRANSFER",
            resource_units=3,
        )

        tx = Transfer(
            "fee-transfer-001",
            "alice",
            "bob",
            drika_to_native_units(10),
        )

        self.ledger.transfer_with_fee(
            tx,
            fee_quote=quote,
            fee_recipient="network",
        )

        self.reopen()

        self.assertEqual(
            self.ledger.balance_of("alice"),
            drika_to_native_units(100)
            - drika_to_native_units(10)
            - quote.fee_base_units,
        )
        self.assertEqual(
            self.ledger.balance_of("bob"),
            drika_to_native_units(10),
        )
        self.assertEqual(
            self.ledger.balance_of("network"),
            quote.fee_base_units,
        )

        payment = self.ledger.fee_payment_for("fee-transfer-001")
        self.assertIsNotNone(payment)
        self.assertEqual(payment.payer, "alice")
        self.assertEqual(payment.fee_recipient, "network")
        self.assertEqual(payment.fee_drika, 5)
        self.assertEqual(payment.fee_base_units, quote.fee_base_units)

    def test_issuance_and_transfer_cannot_reuse_transaction_id(self):
        amount = drika_to_native_units(5)
        self.ledger.issue_to("shared-id", "bob", amount)

        with self.assertRaises(DuplicateTransaction):
            self.ledger.transfer(
                Transfer(
                    "shared-id",
                    "alice",
                    "carol",
                    drika_to_native_units(1),
                )
            )

        self.assertEqual(self.ledger.balance_of("carol"), 0)

    def test_failed_transfer_does_not_change_persisted_state(self):
        before = self.ledger.balance_of("alice")

        with self.assertRaises(LedgerError):
            self.ledger.transfer(
                Transfer(
                    "invalid-transfer",
                    "alice",
                    "bob",
                    drika_to_native_units(200),
                )
            )

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), before)
        self.assertEqual(self.ledger.balance_of("bob"), 0)
        self.assertFalse(
            self.ledger.transaction_exists("invalid-transfer")
        )

    def test_multiple_instances_do_not_lose_persisted_transfers(self):
        second = SQLiteNativeLedger(self.db_path)

        try:
            first_tx = Transfer(
                "instance-one-transfer",
                "alice",
                "bob",
                drika_to_native_units(10),
            )
            second_tx = Transfer(
                "instance-two-transfer",
                "alice",
                "carol",
                drika_to_native_units(5),
            )

            self.ledger.transfer(first_tx)
            second.transfer(second_tx)
        finally:
            second.close()

        self.reopen()

        self.assertEqual(
            self.ledger.balance_of("alice"),
            drika_to_native_units(85),
        )
        self.assertEqual(
            self.ledger.balance_of("bob"),
            drika_to_native_units(10),
        )
        self.assertEqual(
            self.ledger.balance_of("carol"),
            drika_to_native_units(5),
        )
        self.assertTrue(
            self.ledger.transaction_exists("instance-one-transfer")
        )
        self.assertTrue(
            self.ledger.transaction_exists("instance-two-transfer")
        )

    def test_fee_insert_failure_rolls_back_transfer_and_balances(self):
        import sqlite3

        quote = FeePolicy(
            base_fee_drika={"TRANSFER": 2},
            price_per_resource_unit_drika=1,
            max_fee_drika=100,
        ).quote(
            operation_type="TRANSFER",
            resource_units=3,
        )

        alice_before = self.ledger.balance_of("alice")
        bob_before = self.ledger.balance_of("bob")
        network_before = self.ledger.balance_of("network")
        supply_before = self.ledger.issued_supply

        tx_id = "forced-fee-persistence-failure"
        tx = Transfer(
            tx_id,
            "alice",
            "bob",
            drika_to_native_units(10),
        )

        with patch(
            "platform_core.native_ledger.storage.SQLiteStorageTransaction.insert_fee_payment",
            side_effect=sqlite3.IntegrityError(
                "forced fee persistence failure"
            ),
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.ledger.transfer_with_fee(
                    tx,
                    fee_quote=quote,
                    fee_recipient="network",
                )

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(
            self.ledger.balance_of("network"),
            network_before,
        )
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists(tx_id))
        self.assertIsNone(self.ledger.fee_payment_for(tx_id))

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(
            self.ledger.balance_of("network"),
            network_before,
        )
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists(tx_id))
        self.assertIsNone(self.ledger.fee_payment_for(tx_id))

    def test_persistence_failure_rolls_back_memory_and_database(self):
        import sqlite3

        alice_before = self.ledger.balance_of("alice")
        bob_before = self.ledger.balance_of("bob")
        supply_before = self.ledger.issued_supply

        tx_id = "forced-persistence-failure"
        tx = Transfer(
            tx_id,
            "alice",
            "bob",
            drika_to_native_units(10),
        )

        with patch(
            "platform_core.native_ledger.transaction.LedgerTransaction.insert_transfer",
            side_effect=sqlite3.IntegrityError(
                "forced persistence failure"
            ),
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.ledger.transfer(tx)

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists(tx_id))

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists(tx_id))

    def test_database_enforces_global_operation_id_uniqueness(self):
        tx_id = "global-operation-id"
        amount = drika_to_native_units(5)

        self.ledger.issue_to(tx_id, "bob", amount)

        with self.assertRaises(DuplicateTransaction):
            self.ledger.transfer(
                Transfer(
                    tx_id,
                    "alice",
                    "bob",
                    drika_to_native_units(1),
                )
            )

        self.assertTrue(self.ledger.transaction_exists(tx_id))
        self.assertIsNotNone(self.ledger.issuance_for(tx_id))

    def test_issuance_and_transfer_share_duplicate_id_protection(self):
        self.ledger.transfer(
            Transfer(
                "shared-transfer-id",
                "alice",
                "bob",
                drika_to_native_units(1),
            )
        )

        self.reopen()

        with self.assertRaises(DuplicateTransaction):
            self.ledger.issue_to(
                "shared-transfer-id",
                "carol",
                drika_to_native_units(1),
            )

        self.assertEqual(self.ledger.balance_of("carol"), 0)



    def test_transfer_atomically_enqueues_outbox(self):
        import json
        import sqlite3

        tx = Transfer(
            "outbox-transfer-001",
            "alice",
            "bob",
            drika_to_native_units(10),
        )
        payload = {"event": "transfer", "reference": "payment-001"}

        self.ledger.transfer(
            tx,
            outbox_destination="external-service",
            outbox_payload=payload,
        )

        with sqlite3.connect(self.db_path) as connection:
            row = connection.execute(
                """
                SELECT tracking_id, operation_id, destination, payload_json
                FROM ledger_outbox
                WHERE tracking_id = ?
                """,
                (tx.tx_id,),
            ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], tx.tx_id)
        self.assertEqual(row[1], tx.tx_id)
        self.assertEqual(row[2], "external-service")
        self.assertEqual(json.loads(row[3]), payload)

        self.reopen()
        self.assertTrue(self.ledger.transaction_exists(tx.tx_id))

    def test_outbox_replay_does_not_insert_duplicate_record(self):
        import sqlite3

        tx = Transfer(
            "outbox-transfer-002",
            "alice",
            "bob",
            drika_to_native_units(10),
        )
        kwargs = {
            "outbox_destination": "external-service",
            "outbox_payload": {"event": "transfer"},
        }

        first_result = self.ledger.transfer(tx, **kwargs)
        replay_result = self.ledger.transfer(tx, **kwargs)

        self.assertEqual(replay_result, first_result)

        with sqlite3.connect(self.db_path) as connection:
            count = connection.execute(
                """
                SELECT COUNT(*)
                FROM ledger_outbox
                WHERE tracking_id = ?
                """,
                (tx.tx_id,),
            ).fetchone()[0]

        self.assertEqual(count, 1)
        self.assertEqual(
            self.ledger.balance_of("alice"),
            drika_to_native_units(90),
        )

    def test_outbox_request_changes_are_rejected(self):
        tx = Transfer(
            "outbox-transfer-003",
            "alice",
            "bob",
            drika_to_native_units(10),
        )

        self.ledger.transfer(
            tx,
            outbox_destination="external-service",
            outbox_payload={"event": "transfer"},
        )

        with self.assertRaises(DuplicateTransaction):
            self.ledger.transfer(
                tx,
                outbox_destination="another-service",
                outbox_payload={"event": "transfer"},
            )

        with self.assertRaises(DuplicateTransaction):
            self.ledger.transfer(
                tx,
                outbox_destination="external-service",
                outbox_payload={"event": "different"},
            )

        self.assertEqual(
            self.ledger.balance_of("alice"),
            drika_to_native_units(90),
        )

    def test_outbox_insert_failure_rolls_back_transfer_and_idempotency(self):
        import sqlite3

        tx = Transfer(
            "outbox-transfer-004",
            "alice",
            "bob",
            drika_to_native_units(10),
        )
        alice_before = self.ledger.balance_of("alice")
        bob_before = self.ledger.balance_of("bob")
        supply_before = self.ledger.issued_supply

        with patch(
            "platform_core.native_ledger.transaction.LedgerTransaction.insert_outbox_record",
            side_effect=sqlite3.IntegrityError(
                "forced Outbox persistence failure"
            ),
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.ledger.transfer(
                    tx,
                    outbox_destination="external-service",
                    outbox_payload={"event": "transfer"},
                )

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists(tx.tx_id))

        self.reopen()

        self.assertEqual(self.ledger.balance_of("alice"), alice_before)
        self.assertEqual(self.ledger.balance_of("bob"), bob_before)
        self.assertEqual(self.ledger.issued_supply, supply_before)
        self.assertFalse(self.ledger.transaction_exists(tx.tx_id))

        with sqlite3.connect(self.db_path) as connection:
            idempotency_count = connection.execute(
                "SELECT COUNT(*) FROM ledger_idempotency WHERE operation_id = ?",
                (tx.tx_id,),
            ).fetchone()[0]
            outbox_count = connection.execute(
                "SELECT COUNT(*) FROM ledger_outbox WHERE tracking_id = ?",
                (tx.tx_id,),
            ).fetchone()[0]

        self.assertEqual(idempotency_count, 0)
        self.assertEqual(outbox_count, 0)

    def test_finance_transfer_outbox_dispatch_recovers_after_restart(self):
        from platform_core.native_ledger.outbox import (
            DestinationStatus,
            OutboxDispatchStatus,
        )

        tx = Transfer(
            "outbox-integration-001",
            "alice",
            "bob",
            drika_to_native_units(10),
        )
        payload = {"event": "transfer", "reference": "integration-001"}

        self.ledger.transfer(
            tx,
            outbox_destination="external-service",
            outbox_payload=payload,
        )

        self.reopen()

        class Destination:
            name = "external-service"

            def __init__(self):
                self.effects = {}
                self.deliveries = 0

            def get_status(self, *, idempotency_key):
                return (
                    DestinationStatus.COMPLETED
                    if idempotency_key in self.effects
                    else DestinationStatus.NOT_FOUND
                )

            def deliver(self, *, idempotency_key, payload):
                self.deliveries += 1
                self.effects.setdefault(idempotency_key, dict(payload))

        destination = Destination()
        engine = self.ledger._adapter._ledger_engine
        dispatcher = engine.create_outbox_dispatcher(destination)

        result = dispatcher.dispatch(tx.tx_id)
        self.assertEqual(result, OutboxDispatchStatus.COMPLETED)
        self.assertEqual(destination.deliveries, 1)
        self.assertEqual(destination.effects[tx.tx_id], payload)

        replay = self.ledger.transfer(
            tx,
            outbox_destination="external-service",
            outbox_payload=payload,
        )
        self.assertEqual(replay.tx_id, tx.tx_id)

        result = dispatcher.dispatch(tx.tx_id)
        self.assertEqual(result, OutboxDispatchStatus.COMPLETED)
        self.assertEqual(destination.deliveries, 1)

        with engine.transaction() as transaction:
            record = transaction.get_outbox_record(tx.tx_id)

        self.assertEqual(record["status"], "COMPLETED")
        self.assertEqual(record["attempts"], 1)
        self.assertEqual(self.ledger.balance_of("alice"), drika_to_native_units(90))



    def test_native_amount_scale_marker_is_stable_on_empty_ledger(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                run_native_ledger_migration(connection)

            with engine.begin() as connection:
                run_native_ledger_migration(connection)

            with engine.connect() as connection:
                marker = connection.exec_driver_sql(
                    "SELECT value FROM ledger_meta WHERE key = 'native_amount_scale'"
                ).scalar_one()

            self.assertEqual(marker, "2")
        finally:
            engine.dispose()

    def test_populated_unmarked_ledger_fails_closed_and_rolls_back(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                run_native_ledger_migration(connection)

            with engine.begin() as connection:
                connection.exec_driver_sql(
                    "DELETE FROM ledger_meta WHERE key = 'native_amount_scale'"
                )
                connection.exec_driver_sql(
                    "INSERT INTO ledger_balances(account, amount) VALUES (?, ?)",
                    ("scale-test-account", "7"),
                )

            with self.assertRaisesRegex(RuntimeError, "scale is unknown"):
                with engine.begin() as connection:
                    run_native_ledger_migration(connection)

            with engine.connect() as connection:
                amount = connection.exec_driver_sql(
                    "SELECT amount FROM ledger_balances WHERE account = ?",
                    ("scale-test-account",),
                ).scalar_one()
                marker_count = connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM ledger_meta WHERE key = 'native_amount_scale'"
                ).scalar_one()

            self.assertEqual(amount, "7")
            self.assertEqual(marker_count, 0)
        finally:
            engine.dispose()


    def test_ad013_new_transfer_and_issuance_record_execution_time(self):
        import sqlite3
        from datetime import datetime

        self.ledger.transfer(Transfer(
            "ad013-transfer-time", "alice", "bob",
            drika_to_native_units(2),
        ))
        self.ledger.issue_to(
            "ad013-issuance-time", "carol",
            drika_to_native_units(3),
        )

        with sqlite3.connect(self.db_path) as connection:
            transfer = connection.execute(
                """SELECT pricing_decision_at, price_valid_from,
                          price_valid_until, executed_at
                   FROM ledger_transfers WHERE tx_id = ?""",
                ("ad013-transfer-time",),
            ).fetchone()
            issuance = connection.execute(
                """SELECT pricing_decision_at, price_valid_from,
                          price_valid_until, executed_at
                   FROM ledger_issuances WHERE tx_id = ?""",
                ("ad013-issuance-time",),
            ).fetchone()

        for record in (transfer, issuance):
            self.assertIsNotNone(record)
            self.assertEqual(record[:3], (None, None, None))
            self.assertTrue(record[3])
            parsed = datetime.fromisoformat(record[3].replace("Z", "+00:00"))
            self.assertIsNotNone(parsed.tzinfo)
            self.assertIsNotNone(parsed.utcoffset())

    def test_ad013_execution_time_survives_restart(self):
        import sqlite3

        self.ledger.transfer(Transfer(
            "ad013-restart-time", "alice", "bob",
            drika_to_native_units(2),
        ))
        with sqlite3.connect(self.db_path) as connection:
            before = connection.execute(
                "SELECT executed_at FROM ledger_transfers WHERE tx_id = ?",
                ("ad013-restart-time",),
            ).fetchone()

        self.assertTrue(before and before[0])
        self.reopen()

        with sqlite3.connect(self.db_path) as connection:
            after = connection.execute(
                "SELECT executed_at FROM ledger_transfers WHERE tx_id = ?",
                ("ad013-restart-time",),
            ).fetchone()

        self.assertEqual(after, before)

    def test_ad013_replay_preserves_original_execution_time(self):
        import sqlite3

        tx = Transfer(
            "ad013-replay-time", "alice", "bob",
            drika_to_native_units(2),
        )
        first_result = self.ledger.transfer(tx)

        with sqlite3.connect(self.db_path) as connection:
            before = connection.execute(
                "SELECT executed_at FROM ledger_transfers WHERE tx_id = ?",
                (tx.tx_id,),
            ).fetchone()

        self.assertTrue(before and before[0])
        self.reopen()
        replay_result = self.ledger.transfer(tx)

        with sqlite3.connect(self.db_path) as connection:
            after = connection.execute(
                "SELECT executed_at FROM ledger_transfers WHERE tx_id = ?",
                (tx.tx_id,),
            ).fetchone()

        self.assertEqual(replay_result, first_result)
        self.assertEqual(after, before)

    def test_ad013_rollback_leaves_no_temporal_evidence(self):
        import sqlite3

        tx = Transfer(
            "ad013-rollback-time", "alice", "bob",
            drika_to_native_units(2),
        )
        with patch(
            "platform_core.native_ledger.transaction.LedgerTransaction.insert_outbox_record",
            side_effect=sqlite3.IntegrityError("forced AD013 rollback"),
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.ledger.transfer(
                    tx,
                    outbox_destination="ad013-test-destination",
                    outbox_payload={"event": "test"},
                )

        self.assertFalse(self.ledger.transaction_exists(tx.tx_id))
        with sqlite3.connect(self.db_path) as connection:
            record = connection.execute(
                "SELECT executed_at FROM ledger_transfers WHERE tx_id = ?",
                (tx.tx_id,),
            ).fetchone()

        self.assertIsNone(record)

if __name__ == "__main__":
    unittest.main()
