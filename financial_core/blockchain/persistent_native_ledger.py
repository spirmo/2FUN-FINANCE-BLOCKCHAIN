import hashlib
import json
from datetime import datetime, timezone

"""SQLite-backed persistent native 2FUNC ledger."""


from financial_core.blockchain.native_ledger import (
    DuplicateTransaction,
    InsufficientBalance,
    FeePayment,
    Issuance,
    LedgerError,
    NativeLedger,
    Transfer,
)


class SQLiteNativeLedger(NativeLedger):
    """Persistent NativeLedger with atomic SQLite state snapshots.

    The database is the durable source of truth for this ledger instance.
    Existing NativeLedger remains unchanged and available for in-memory use.
    """

    def __init__(self, db_path, initial_balances=None):
        if not isinstance(db_path, str) or not db_path.strip():
            raise LedgerError("a non-empty SQLite database path is required")

        from platform_core.native_ledger.engine import NativeLedgerEngine
        from platform_core.native_ledger.adapters.finance import FinanceLedgerAdapter
        from financial_core.twofunc.supply import (
            decimal_drika_to_native_units,
            drika_to_native_units,
        )

        self._db_path = db_path
        self._temporal_evidence = {}
        self._adapter = FinanceLedgerAdapter(
            NativeLedgerEngine.for_database_path(db_path),
            drika_to_base_units=drika_to_native_units,
            decimal_drika_to_base_units=decimal_drika_to_native_units,
        )

        try:
            self._adapter.prepare_storage()
            state = self._adapter.load_ledger_state()

            if state.get("initialized") == "1":
                self._load_state()
            else:
                super().__init__(initial_balances)
                with self._adapter.transaction() as transaction:
                    self._persist_state(transaction=transaction)

        except ValueError as exc:
            self._adapter.close()
            raise LedgerError(str(exc)) from exc
        except BaseException:
            self._adapter.close()
            raise


    def _load_state(self, transaction=None):
        from financial_core.twofunc.supply import MAX_SUPPLY_NATIVE_UNITS

        state = (
            transaction.load_ledger_state()
            if transaction is not None
            else self._adapter.load_ledger_state()
        )

        balances = {
            account: int(amount)
            for account, amount in state["balances"]
        }

        issued_value = state.get("issued_supply")
        if issued_value is None:
            raise LedgerError("persistent ledger has no issued-supply record")

        issued_supply = int(issued_value)
        if issued_supply < 0 or issued_supply > MAX_SUPPLY_NATIVE_UNITS:
            raise LedgerError("persistent issued supply is outside the supply cap")
        if sum(balances.values()) != issued_supply:
            raise LedgerError("persistent balances do not match issued supply")

        super().__init__(balances)
        self._issued_supply = issued_supply

        self._temporal_evidence = {}

        for row in state["transfers"]:
            if len(row) == 4:
                tx_id, sender, recipient, amount = row
                requested_value = None
                requested_unit_code = None
                temporal = (None, None, None, None)
            elif len(row) == 6:
                (
                    tx_id, sender, recipient, amount,
                    requested_value, requested_unit_code,
                ) = row
                temporal = (None, None, None, None)
            elif len(row) == 10:
                (
                    tx_id, sender, recipient, amount,
                    requested_value, requested_unit_code, *temporal,
                ) = row
            else:
                raise LedgerError("invalid persistent transfer record shape")

            self._temporal_evidence[tx_id] = dict(zip(
                ("pricing_decision_at", "price_valid_from",
                 "price_valid_until", "executed_at"), temporal
            ))

            self._transactions[tx_id] = Transfer(
                tx_id, sender, recipient, int(amount),
                requested_value, requested_unit_code,
            )

        for row in state["issuances"]:
            if len(row) == 3:
                tx_id, recipient, amount = row
                requested_value = None
                requested_unit_code = None
                temporal = (None, None, None, None)
            elif len(row) == 5:
                (
                    tx_id, recipient, amount,
                    requested_value, requested_unit_code,
                ) = row
                temporal = (None, None, None, None)
            elif len(row) == 9:
                (
                    tx_id, recipient, amount,
                    requested_value, requested_unit_code, *temporal,
                ) = row
            else:
                raise LedgerError("invalid persistent issuance record shape")

            self._temporal_evidence[tx_id] = dict(zip(
                ("pricing_decision_at", "price_valid_from",
                 "price_valid_until", "executed_at"), temporal
            ))

            self._issuances[tx_id] = Issuance(
                tx_id, recipient, int(amount),
                requested_value, requested_unit_code,
            )

        for row in state["fee_payments"]:
            tx_id, payer, recipient, fee_recipient, op, units, drika, base = row
            self._fee_payments[tx_id] = FeePayment(
                tx_id=tx_id,
                payer=payer,
                transfer_recipient=recipient,
                fee_recipient=fee_recipient,
                operation_type=op,
                resource_units=units,
                fee_drika=int(drika),
                fee_base_units=int(base),
            )

        transfer_ids = set(self._transactions)
        issuance_ids = set(self._issuances)

        if transfer_ids & issuance_ids:
            raise LedgerError("persistent ledger reuses a transaction ID")
        if set(self._fee_payments) - transfer_ids:
            raise LedgerError("persistent fee record has no corresponding transfer")

    def _persist_state(self, previous_state=None, transaction=None):
        """Persist changes through the typed Native Ledger transaction."""
        if transaction is None:
            raise LedgerError("an active Native Ledger transaction is required")

        if previous_state is None:
            old_balances = {}
            old_transactions = {}
            old_issuances = {}
            old_fee_payments = {}
            old_temporal_evidence = {}
            old_supply = None
        else:
            (
                old_balances,
                old_supply,
                old_transactions,
                old_issuances,
                old_fee_payments,
                old_temporal_evidence,
            ) = previous_state

        for old_records, current_records, label in (
            (old_transactions, self._transactions, "transfer"),
            (old_issuances, self._issuances, "issuance"),
            (old_fee_payments, self._fee_payments, "fee"),
        ):
            for record_id, old_record in old_records.items():
                if current_records.get(record_id) != old_record:
                    raise LedgerError(f"existing {label} records are immutable")

        for record_id, old_evidence in old_temporal_evidence.items():
            if self._temporal_evidence.get(record_id) != old_evidence:
                raise LedgerError("existing transaction temporal evidence is immutable")

        for account in old_balances.keys() - self._balances.keys():
            transaction.delete_balance(account)

        for account, amount in self._balances.items():
            if old_balances.get(account) != amount:
                transaction.set_balance(account, amount)

        for tx_id, item in self._transactions.items():
            if tx_id not in old_transactions:
                evidence = self._temporal_evidence.setdefault(tx_id, {
                    "pricing_decision_at": None,
                    "price_valid_from": None,
                    "price_valid_until": None,
                    "executed_at": datetime.now(timezone.utc).isoformat(),
                })
                transaction.insert_operation(tx_id, "TRANSFER")
                transaction.insert_transfer(
                        tx_id,
                        item.sender,
                        item.recipient,
                        item.amount,
                        requested_value=item.requested_value,
                        requested_unit_code=item.requested_unit_code,
                        **evidence,
                    )

        for tx_id, item in self._issuances.items():
            if tx_id not in old_issuances:
                evidence = self._temporal_evidence.setdefault(tx_id, {
                    "pricing_decision_at": None,
                    "price_valid_from": None,
                    "price_valid_until": None,
                    "executed_at": datetime.now(timezone.utc).isoformat(),
                })
                transaction.insert_operation(tx_id, "ISSUANCE")
                transaction.insert_issuance(
                        tx_id,
                        item.recipient,
                        item.amount,
                        requested_value=item.requested_value,
                        requested_unit_code=item.requested_unit_code,
                        **evidence,
                    )

        for tx_id, item in self._fee_payments.items():
            if tx_id not in old_fee_payments:
                transaction.insert_fee_payment((
                    item.tx_id,
                    item.payer,
                    item.transfer_recipient,
                    item.fee_recipient,
                    item.operation_type,
                    item.resource_units,
                    item.fee_drika,
                    item.fee_base_units,
                ))

        if old_supply != self._issued_supply:
            transaction.set_ledger_meta(
                "issued_supply", str(self._issued_supply)
            )

        transaction.set_ledger_meta("initialized", "1")


    def _snapshot_memory(self):
        return (
            self._balances.copy(),
            self._issued_supply,
            self._transactions.copy(),
            self._issuances.copy(),
            self._fee_payments.copy(),
            {key: value.copy() for key, value in self._temporal_evidence.items()},
        )

    def _restore_memory(self, snapshot):
        (
            self._balances,
            self._issued_supply,
            self._transactions,
            self._issuances,
            self._fee_payments,
            self._temporal_evidence,
        ) = snapshot


    def _run_persisted(
        self,
        operation,
        *args,
        _before_operation=None,
        _before_commit=None,
        **kwargs,
    ):
        """Run ledger and related writes in one Native Ledger transaction."""
        snapshot = self._snapshot_memory()

        try:
            with self._adapter.transaction() as transaction:
                self._load_state(transaction=transaction)
                persisted_snapshot = self._snapshot_memory()

                if _before_operation is not None:
                    _before_operation(transaction)

                result = operation(*args, **kwargs)

                self._persist_state(
                    previous_state=persisted_snapshot,
                    transaction=transaction,
                )

                if _before_commit is not None:
                    _before_commit(transaction, result)

            return result

        except BaseException:
            self._restore_memory(snapshot)
            raise

    def issue_to_atomic(
        self,
        tx_id: str,
        recipient: str,
        amount: int,
        *,
        before_commit,
        before_operation=None,
        requested_value=None,
        requested_unit_code=None,
    ) -> Issuance:
        """Issue once and execute related writes in one SQLite transaction."""
        if not callable(before_commit):
            raise LedgerError("before_commit must be callable")
        if before_operation is not None and not callable(before_operation):
            raise LedgerError("before_operation must be callable")

        def issue_or_reuse():
            existing = self._issuances.get(tx_id)
            if existing is not None:
                return existing
            return super(SQLiteNativeLedger, self).issue_to(
                tx_id,
                recipient,
                amount,
                requested_value=requested_value,
                requested_unit_code=requested_unit_code,
            )

        return self._run_persisted(
            issue_or_reuse,
            _before_operation=before_operation,
            _before_commit=before_commit,
        )

    def issue_to(
        self,
        tx_id: str,
        recipient: str,
        amount: int,
        *,
        requested_value=None,
        requested_unit_code=None,
    ) -> Issuance:
        return self._run_persisted(
            super().issue_to,
            tx_id,
            recipient,
            amount,
            requested_value=requested_value,
            requested_unit_code=requested_unit_code,
        )

    def issue_to_unit(
        self,
        tx_id: str,
        recipient: str,
        amount: int,
        unit_code: str,
        *,
        transaction_time: datetime,
        expected_version=None,
    ) -> Issuance:
        """Convert an exact registered unit amount before persistent issuance."""
        base_units = self._adapter.convert_value_unit_to_base_units(
            amount,
            unit_code,
            transaction_time,
            expected_version=expected_version,
        )
        return self.issue_to(
            tx_id,
            recipient,
            base_units,
            requested_value=str(amount),
            requested_unit_code=unit_code,
        )

    def _transfer_current_state(self, tx: Transfer) -> Transfer:
        if (
            isinstance(tx, Transfer)
            and isinstance(tx.tx_id, str)
            and tx.tx_id in self._issuances
        ):
            raise DuplicateTransaction(
                "transaction ID has already been used"
            )
        return super().transfer(tx)

    def transfer_in_unit(
        self,
        tx_id: str,
        sender: str,
        recipient: str,
        amount: int,
        unit_code: str,
        *,
        transaction_time: datetime,
        expected_version=None,
        outbox_destination=None,
        outbox_payload=None,
    ) -> Transfer:
        """Convert an exact registered unit amount before persistent transfer."""
        base_units = self._adapter.convert_value_unit_to_base_units(
            amount,
            unit_code,
            transaction_time,
            expected_version=expected_version,
        )
        tx = Transfer(
            tx_id,
            sender,
            recipient,
            base_units,
            str(amount),
            unit_code,
        )
        return self.transfer(
            tx,
            outbox_destination=outbox_destination,
            outbox_payload=outbox_payload,
        )

    def transfer(
        self,
        tx: Transfer,
        *,
        outbox_destination=None,
        outbox_payload=None,
    ) -> Transfer:
        """Execute or replay a transfer and optionally enqueue external delivery."""
        if not isinstance(tx, Transfer):
            raise LedgerError("transfer must be a Transfer instance")

        if (outbox_destination is None) != (outbox_payload is None):
            raise LedgerError(
                "outbox_destination and outbox_payload must be provided together"
            )

        request_data = {
            "tx_id": tx.tx_id,
            "sender": tx.sender,
            "recipient": tx.recipient,
            "amount": tx.amount,
        }

        outbox_payload_json = None
        if outbox_destination is not None:
            if (
                not isinstance(outbox_destination, str)
                or not outbox_destination.strip()
            ):
                raise LedgerError("outbox destination must be a non-empty string")
            if not isinstance(outbox_payload, dict):
                raise LedgerError("outbox payload must be a dictionary")

            try:
                outbox_payload_json = json.dumps(
                    outbox_payload,
                    sort_keys=True,
                    separators=(",", ":"),
                )
            except (TypeError, ValueError) as exc:
                raise LedgerError("outbox payload must be JSON serializable") from exc

            request_data["outbox"] = {
                "destination": outbox_destination,
                "payload": json.loads(outbox_payload_json),
            }

        request_json = json.dumps(
            request_data, sort_keys=True, separators=(",", ":")
        )
        request_hash = hashlib.sha256(
            request_json.encode("utf-8")
        ).hexdigest()

        replay = {}

        def check_existing(transaction):
            existing = transaction.get_idempotency_record(tx.tx_id)
            if existing is None:
                return

            if existing["request_hash"] != request_hash:
                raise DuplicateTransaction(
                    "operation ID was reused with a different request"
                )

            try:
                result_data = json.loads(existing["result_json"])
                replay["result"] = Transfer(**result_data)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise LedgerError(
                    "stored idempotency result is invalid"
                ) from exc

        def execute_transfer():
            if "result" in replay:
                return replay["result"]
            return self._transfer_current_state(tx)

        def persist_result(transaction, result):
            if "result" in replay:
                return

            result_json = json.dumps(
                {
                    "tx_id": result.tx_id,
                    "sender": result.sender,
                    "recipient": result.recipient,
                    "amount": result.amount,
                    "requested_value": result.requested_value,
                    "requested_unit_code": result.requested_unit_code,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            created_at = datetime.now(timezone.utc).isoformat()

            transaction.insert_idempotency_record(
                tx.tx_id,
                request_hash,
                result_json,
                created_at,
            )

            if outbox_destination is not None:
                transaction.insert_outbox_record(
                    tx.tx_id,
                    tx.tx_id,
                    outbox_destination,
                    outbox_payload_json,
                    created_at,
                )

        return self._run_persisted(
            execute_transfer,
            _before_operation=check_existing,
            _before_commit=persist_result,
        )

    def _transfer_with_fee_current_state(
        self,
        tx: Transfer,
        *,
        fee_quote,
        fee_recipient: str,
    ) -> Transfer:
        if (
            isinstance(tx, Transfer)
            and isinstance(tx.tx_id, str)
            and tx.tx_id in self._issuances
        ):
            raise DuplicateTransaction(
                "transaction ID has already been used"
            )
        return super().transfer_with_fee(
            tx,
            fee_quote=fee_quote,
            fee_recipient=fee_recipient,
        )

    def transfer_with_fee(
        self,
        tx: Transfer,
        *,
        fee_quote,
        fee_recipient: str,
    ) -> Transfer:
        from financial_core.blockchain.fee_policy import FeeQuote
        from platform_core.native_ledger.contracts import (
            TransferWithFeeRequest,
            DuplicateOperationError,
            InsufficientBalanceError,
            NativeLedgerOperationError,
        )

        if not isinstance(tx, Transfer):
            raise LedgerError("expected a Transfer")
        if not isinstance(fee_quote, FeeQuote):
            raise LedgerError("expected a FeeQuote")
        if not isinstance(tx.tx_id, str) or not tx.tx_id.strip():
            raise LedgerError("transaction ID is required")
        if not isinstance(tx.sender, str) or not tx.sender.strip():
            raise LedgerError("sender is required")
        if not isinstance(tx.recipient, str) or not tx.recipient.strip():
            raise LedgerError("recipient is required")
        if tx.sender == tx.recipient:
            raise LedgerError("sender and recipient must differ")
        if isinstance(tx.amount, bool) or not isinstance(tx.amount, int) or tx.amount <= 0:
            raise LedgerError("transfer amount must be a positive integer")
        if not isinstance(fee_quote.operation_type, str) or not fee_quote.operation_type.strip():
            raise LedgerError("fee operation type is required")
        if isinstance(fee_quote.resource_units, bool) or not isinstance(fee_quote.resource_units, int) or fee_quote.resource_units < 0:
            raise LedgerError("fee resource units are invalid")
        if isinstance(fee_quote.fee_drika, bool) or not isinstance(fee_quote.fee_drika, int) or fee_quote.fee_drika < 0:
            raise LedgerError("fee Drika amount is invalid")
        if not isinstance(fee_recipient, str) or not fee_recipient.strip():
            raise LedgerError("fee recipient is required")
        if fee_recipient in (tx.sender, tx.recipient):
            raise LedgerError("fee recipient must differ from transfer parties")

        request = TransferWithFeeRequest(
            operation_id=tx.tx_id,
            sender=tx.sender,
            recipient=tx.recipient,
            amount_base_units=tx.amount,
            fee_recipient=fee_recipient,
            fee_drika=fee_quote.fee_drika,
            fee_base_units=fee_quote.fee_base_units,
            operation_type=fee_quote.operation_type,
            resource_units=fee_quote.resource_units,
        )

        try:
            result = self._adapter.transfer_with_fee(request)
        except DuplicateOperationError as exc:
            raise DuplicateTransaction(str(exc)) from exc
        except InsufficientBalanceError as exc:
            raise InsufficientBalance(str(exc)) from exc
        except NativeLedgerOperationError as exc:
            raise LedgerError(str(exc)) from exc
        except ValueError as exc:
            raise LedgerError(str(exc)) from exc

        self._balances[tx.sender] = result.sender_balance_after
        self._balances[tx.recipient] = result.recipient_balance_after
        self._balances[fee_recipient] = result.fee_recipient_balance_after
        self._transactions[tx.tx_id] = tx
        self._fee_payments[tx.tx_id] = FeePayment(
            tx_id=tx.tx_id,
            payer=tx.sender,
            transfer_recipient=tx.recipient,
            fee_recipient=fee_recipient,
            operation_type=fee_quote.operation_type,
            resource_units=fee_quote.resource_units,
            fee_drika=fee_quote.fee_drika,
            fee_base_units=fee_quote.fee_base_units,
        )
        return tx

    def close(self):
        connection = getattr(self, "_db", None)
        self._db = None

        if connection is not None:
            connection.close()

        adapter = getattr(self, "_adapter", None)
        if adapter is not None:
            adapter.close()
            self._adapter = None

    def __enter__(self):
        if self._db is None:
            raise LedgerError("persistent ledger is closed")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False
