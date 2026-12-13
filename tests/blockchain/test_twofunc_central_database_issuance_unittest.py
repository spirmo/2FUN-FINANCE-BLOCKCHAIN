"""Integration tests for 2FUNC issuance on a copy of the central database."""

import os
import sqlite3
import tempfile
import unittest
import uuid

from datetime import date
from pathlib import Path

from financial_core.blockchain.persistent_native_ledger import SQLiteNativeLedger
from financial_core.twofunc.issuance_coordinator import TwoFuncIssuanceCoordinator
from financial_core.twofunc.release_schedule import ReleaseStage, TwoFuncReleaseSchedule
from financial_core.twofunc.release_state import (
    ReleaseStateError,
    TwoFuncReleaseState,
)
from financial_core.twofunc.supply import MAX_SUPPLY, BASE_UNITS_PER_2FUNC


def make_schedule():
    start = date(2026, 1, 1)
    stages = []

    for number in range(1, 11):
        month_index = start.year * 12 + start.month - 1
        month_index += (number - 1) * 6
        year, month_zero = divmod(month_index, 12)
        stages.append(
            ReleaseStage(
                number=number,
                start_date=date(year, month_zero + 1, 1),
                amount=MAX_SUPPLY // 10,
            )
        )

    stages[-1] = ReleaseStage(
        number=10,
        start_date=stages[-1].start_date,
        amount=MAX_SUPPLY - sum(stage.amount for stage in stages[:-1]),
    )
    return TwoFuncReleaseSchedule(stages)


class CentralDatabaseIssuanceIntegrationTests(unittest.TestCase):
    def setUp(self):
        configured_path = os.environ.get("TWOFUN_CENTRAL_DB")
        if not configured_path:
            self.skipTest("Set TWOFUN_CENTRAL_DB to the central SQLite database")

        source = Path(configured_path).expanduser().resolve()
        if not source.is_file():
            self.fail(f"Central database does not exist: {source}")

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "central_test_copy.db"

        source_connection = sqlite3.connect(str(source), timeout=30)
        target_connection = sqlite3.connect(str(self.db_path), timeout=30)
        try:
            source_connection.backup(target_connection)
        finally:
            target_connection.close()
            source_connection.close()

        check = sqlite3.connect(str(self.db_path))
        try:
            integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                self.fail(f"Test database copy is invalid: {integrity}")

            required = {
                "ledger_meta",
                "ledger_balances",
                "ledger_transfers",
                "ledger_issuances",
                "ledger_fee_payments",
                "release_stage_state",
                "release_issuance_records",
            }
            tables = {
                row[0]
                for row in check.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            missing = required - tables
            if missing:
                self.fail(f"Central database copy is missing tables: {sorted(missing)}")

            active = check.execute(
                """
                SELECT stage_number, started_on, issued_amount
                FROM release_stage_state
                WHERE started_on IS NOT NULL
                ORDER BY stage_number DESC
                LIMIT 1
                """
            ).fetchone()

            if active is None:
                check.close()
                check = None
                self.state = TwoFuncReleaseState(str(self.db_path))
                self.state.activate_first_stage(date(2026, 1, 1))
                self.stage_number = 1
                self.recorded_on = date(2026, 1, 1)
            else:
                self.stage_number = int(active[0])
                self.recorded_on = date.fromisoformat(active[1])
                issued = int(active[2])
                allocation = (
                    make_schedule().stage(self.stage_number).amount
                    * BASE_UNITS_PER_2FUNC
                )
                if issued >= allocation:
                    self.skipTest("Active release stage has no remaining allocation")
        finally:
            if check is not None:
                check.close()

        if not hasattr(self, "state"):
            self.state = TwoFuncReleaseState(str(self.db_path))
        self.ledger = SQLiteNativeLedger(str(self.db_path))
        self.schedule = make_schedule()
        self.coordinator = TwoFuncIssuanceCoordinator(
            self.ledger,
            self.state,
            self.schedule,
        )

    def tearDown(self):
        ledger = getattr(self, "ledger", None)
        if ledger is not None:
            ledger.close()
        temp_dir = getattr(self, "temp_dir", None)
        if temp_dir is not None:
            temp_dir.cleanup()

    def test_central_copy_issuance_survives_restart_and_retry(self):
        tx_id = f"central-copy-{uuid.uuid4().hex}"
        account = f"central-test-{uuid.uuid4().hex}"
        amount = 1
        before_supply = self.ledger.issued_supply
        before_release_total = self.state.issuance_total()

        first = self.coordinator.issue(
            tx_id=tx_id,
            recipient=account,
            stage_number=self.stage_number,
            amount=amount,
            recorded_on=self.recorded_on,
        )

        self.assertEqual(first, self.ledger.issuance_for(tx_id))
        self.assertEqual(self.ledger.balance_of(account), amount)
        self.assertEqual(self.state.issuance_record(tx_id)["amount"], amount)
        self.assertEqual(self.ledger.issued_supply, before_supply + amount)
        self.assertEqual(self.state.issuance_total(), before_release_total + amount)

        self.ledger.close()
        self.ledger = SQLiteNativeLedger(str(self.db_path))
        self.state = TwoFuncReleaseState(str(self.db_path))

        self.assertEqual(
            self.state.issuance_record(tx_id)["amount"], amount
        )
        self.assertEqual(
            self.state.issuance_total(), before_release_total + amount
        )

        self.coordinator = TwoFuncIssuanceCoordinator(
            self.ledger,
            self.state,
            self.schedule,
        )

        retry = self.coordinator.issue(
            tx_id=tx_id,
            recipient=account,
            stage_number=self.stage_number,
            amount=amount,
            recorded_on=self.recorded_on,
        )

        self.assertEqual(retry, first)
        self.assertEqual(self.ledger.balance_of(account), amount)
        self.assertEqual(self.ledger.issued_supply, before_supply + amount)
        self.assertEqual(self.state.issuance_total(), before_release_total + amount)

    def test_release_record_failure_rolls_back_central_copy_issuance(self):
        tx_id = f"central-rollback-{uuid.uuid4().hex}"
        account = f"central-test-{uuid.uuid4().hex}"
        before_supply = self.ledger.issued_supply
        before_release_total = self.state.issuance_total()

        self.ledger._db.execute(
            """
            CREATE TRIGGER fail_central_release_insert
            BEFORE INSERT ON release_issuance_records
            BEGIN
                SELECT RAISE(ABORT, 'forced central-copy release failure');
            END
            """
        )
        self.ledger._db.commit()

        with self.assertRaises(ReleaseStateError):
            self.coordinator.issue(
                tx_id=tx_id,
                recipient=account,
                stage_number=self.stage_number,
                amount=1,
                recorded_on=self.recorded_on,
            )

        self.assertEqual(self.ledger.balance_of(account), 0)
        self.assertIsNone(self.ledger.issuance_for(tx_id))
        self.assertIsNone(self.state.issuance_record(tx_id))
        self.assertEqual(self.ledger.issued_supply, before_supply)
        self.assertEqual(self.state.issuance_total(), before_release_total)

        self.ledger.close()
        self.ledger = SQLiteNativeLedger(str(self.db_path))
        self.state = TwoFuncReleaseState(str(self.db_path))

        self.assertEqual(self.ledger.balance_of(account), 0)
        self.assertIsNone(self.ledger.issuance_for(tx_id))
        self.assertEqual(self.ledger.issued_supply, before_supply)
        self.assertIsNone(self.state.issuance_record(tx_id))
        self.assertEqual(self.state.issuance_total(), before_release_total)


if __name__ == "__main__":
    unittest.main()
