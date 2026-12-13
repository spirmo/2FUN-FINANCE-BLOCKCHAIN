"""Coordinate persistent 2FUNC issuance and release-state recording.

This coordinator is not an authoritative on-chain issuer. It connects the
local persistent native ledger to the separate release-state database and
supports recovery when the process stops between those two writes.
"""

from datetime import date
from pathlib import Path

from financial_core.interfaces.native_ledger import (
    DuplicateTransaction,
    Issuance,
    LedgerError,
    NativeLedgerPort,
)
from financial_core.twofunc.release_schedule import (
    TwoFuncReleaseSchedule,
)
from financial_core.twofunc.release_state import (
    ReleaseStateError,
    TwoFuncReleaseState,
)
from financial_core.twofunc.supply import (
    BASE_UNITS_PER_2FUNC,
)


class IssuanceCoordinatorError(RuntimeError):
    """Raised when ledger and release-state records cannot be reconciled."""


class TwoFuncIssuanceCoordinator:
    """Atomically coordinate native issuance and release-state recording."""

    def __init__(
        self,
        ledger: NativeLedgerPort,
        release_state: TwoFuncReleaseState,
        schedule: TwoFuncReleaseSchedule,
    ):
        if not isinstance(release_state, TwoFuncReleaseState):
            raise IssuanceCoordinatorError(
                "release_state must be a TwoFuncReleaseState"
            )
        if not isinstance(schedule, TwoFuncReleaseSchedule):
            raise IssuanceCoordinatorError(
                "schedule must be a TwoFuncReleaseSchedule"
            )

        atomic_issue = getattr(ledger, "issue_to_atomic", None)
        ledger_path = getattr(ledger, "_db_path", None)

        if not callable(atomic_issue) or not ledger_path:
            raise IssuanceCoordinatorError(
                "ledger must support atomic SQLite issuance"
            )
        if release_state.database_path == ":memory:" or str(ledger_path) == ":memory:":
            raise IssuanceCoordinatorError(
                "atomic issuance requires one shared file-backed SQLite database"
            )

        if (
            Path(ledger_path).expanduser().resolve()
            != Path(release_state.database_path).expanduser().resolve()
        ):
            raise IssuanceCoordinatorError(
                "ledger and release state must use the same SQLite database"
            )

        self._ledger = ledger
        self._release_state = release_state
        self._schedule = schedule

    def issue(
        self,
        *,
        tx_id: str,
        recipient: str,
        stage_number: int,
        amount: int,
        recorded_on: date,
    ) -> Issuance:
        """Atomically coordinate ledger issuance and release recording."""
        if not isinstance(tx_id, str) or not tx_id.strip():
            raise IssuanceCoordinatorError("transaction ID is required")
        if not isinstance(recipient, str) or not recipient.strip():
            raise IssuanceCoordinatorError("recipient is required")
        if isinstance(stage_number, bool) or not isinstance(stage_number, int):
            raise IssuanceCoordinatorError("stage number must be an integer")
        if not 1 <= stage_number <= 10:
            raise IssuanceCoordinatorError(
                "stage number must be between 1 and 10"
            )
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise IssuanceCoordinatorError(
                "amount must be a positive integer base-unit amount"
            )
        if not isinstance(recorded_on, date):
            raise IssuanceCoordinatorError("recorded_on must be a date")

        self._schedule.stage(stage_number)

        class ReleaseIssuanceParticipant:
            participant_id = f"release-issuance:{tx_id}"

            def __init__(participant_self):
                participant_self.ledger_record = None

            def execute(participant_self, transaction):
                ledger_record = participant_self.ledger_record
                if (
                    ledger_record is None
                    or ledger_record.tx_id != tx_id
                    or ledger_record.recipient != recipient
                    or ledger_record.amount != amount
                ):
                    raise IssuanceCoordinatorError(
                        "ledger issuance does not match the release request"
                    )

                existing = transaction.get_release_issuance(tx_id)
                if existing is not None:
                    if (
                        int(existing["stage_number"]) != stage_number
                        or int(existing["amount"]) != amount
                    ):
                        raise IssuanceCoordinatorError(
                            "existing release record does not match the request"
                        )
                    return

                self._release_state.record_issuance(
                    self._schedule,
                    tx_id=tx_id,
                    stage_number=stage_number,
                    amount=amount,
                    recorded_on=recorded_on,
                    transaction=transaction,
                )

        participant = ReleaseIssuanceParticipant()

        def validate_no_orphan(transaction):
            ledger_record = self._ledger.issuance_for(tx_id)
            release_record = transaction.get_release_issuance(tx_id)

            if ledger_record is None and release_record is not None:
                raise IssuanceCoordinatorError(
                    "release state has an issuance record absent from the ledger"
                )

        def enlist_release_participant(transaction, ledger_record):
            if (
                ledger_record.tx_id != tx_id
                or ledger_record.recipient != recipient
                or ledger_record.amount != amount
            ):
                raise IssuanceCoordinatorError(
                    "existing ledger issuance does not match the request"
                )

            participant.ledger_record = ledger_record
            transaction.enlist(participant)

        try:
            return self._ledger.issue_to_atomic(
                tx_id,
                recipient,
                amount,
                before_operation=validate_no_orphan,
                before_commit=enlist_release_participant,
            )
        except (ReleaseStateError, LedgerError):
            raise
