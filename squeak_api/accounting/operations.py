from typing import Dict, List, Optional, Any

from sqlalchemy import select, insert, update, exists, func  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import cfg, models
from squeak_api.auth import Actor
from squeak_api.database import transactions
from squeak_api.document import Lecture
from squeak_api.error import GeneralError, UserError
from squeak_api.scalars import (AccountingPositionId, Money, PaymentMethodId,
                                TransactionId, PreparedUndoTransactionId, UserId)
from squeak_api.database import payment_methods
from squeak_api.accounting import PaymentMethod

from . import (TaxRate, Transaction, TransactionType, UndoOperation,
               _taxes_to_db)
from .cash_register import Invoice


def _record_transaction_impl(
    connection: Connection,
    invoice: Invoice,
    value: Money,
    transaction_type: TransactionType,
    accounting_position: AccountingPositionId,
    payment_method: PaymentMethodId,
    actor: Actor,
    associated_tag: Optional[str] = None,
    lectures: Optional[List[Lecture]] = None,
    undo_data: Dict[UndoOperation, str] = {},
    storno_transaction: Optional[int] = None,
    override_taxes: Optional[int] = None,
    comment: Optional[str] = None,
    user_id: Optional[UserId] = None,
) -> Transaction:
    taxes = 0
    if override_taxes is not None:
        taxes = override_taxes
    else:
        match transaction_type.tax_rate():
            case TaxRate.NONE:
                pass
            case TaxRate.REDUCED:
                taxes = _taxes_to_db(cfg.accounting.reduced_tax)
            case TaxRate.FULL:
                taxes = _taxes_to_db(cfg.accounting.full_tax)
            case _:
                raise NotImplementedError()

    stmt = transactions.insert().values(
        {
            "value": value.to_db(),
            "taxes": taxes,
            "transaction_type": transaction_type.to_db_str(),
            "accounting_position_id": accounting_position,
            "payment_method_id": payment_method,
            "user_identifier": associated_tag,
            "username": actor.user and actor.user.identifier,
            "storno_id": storno_transaction,
            "undo_data": {
                op.to_db_str(): val for op, val in undo_data.items()
            },
            "comment": comment
        }
    ).returning(
        transactions.c.transaction_id,
        transactions.c.public_id,
        transactions.c.value,
        transactions.c.net_value,
        transactions.c.taxes,
        transactions.c.transaction_type,
        transactions.c.user_identifier,
        transactions.c.timestamp,
        transactions.c.undone,
        transactions.c.storno_id,
        transactions.c.username,
        transactions.c.comment,
    )
    result = Transaction.from_db(connection.execute(stmt).one())
    if user_id is not None:
        stmt = (
            insert(models.t_user_transactions_mapping)
            .values(user_id=user_id, transaction_id=result.id)
        )
        connection.execute(stmt)

    result.lectures = lectures
    if invoice:
        invoice.record_transaction(result)
    return result


def record_transaction(
    connection: Connection,
    invoice: Invoice,
    value: Money,
    transaction_type: TransactionType,
    accounting_position: AccountingPositionId,
    payment_method: PaymentMethodId,
    actor: Actor,
    associated_tag: Optional[str] = None,
    lectures: Optional[List[Lecture]] = None,
    undo_data: Dict[UndoOperation, str] = {},
    comment: Optional[str] = None,
    user_id: Optional[UserId] = None,
) -> Transaction:
    """
    Writes a new monetary transaction to the database. A positive value is
    considered a revenue, a negative value is considered an expenditure.
    The appropriate taxes are added depending on the transaction type.

    Optionally, the tag of the associated order/deposit can be specified for
    traceability. The result can also be linked to specified lectures, which
    allows e.g. to differentiate between deposit entries. Note that these are
    not written to the database.
    """
    transaction_type.check_sign(value)

    return _record_transaction_impl(
        connection,
        invoice,
        value,
        transaction_type,
        accounting_position,
        payment_method,
        actor,
        associated_tag,
        lectures,
        undo_data,
        comment=comment,
        user_id=user_id
    )


def undo_transaction(
    connection: Connection,
    invoice: Invoice,
    transaction_id: TransactionId,
    actor: Actor,
    payment_method_id: Optional[PaymentMethodId] = None,
) -> Transaction:
    # read the data of the transaction
    import logging
    logging.error(f"debug: undo_transaction {str(transaction_id)}")
    stmt = (
        select(
            transactions.c.transaction_id,
            transactions.c.value,
            transactions.c.net_value,
            transactions.c.taxes,
            transactions.c.transaction_type,
            transactions.c.accounting_position_id,
            transactions.c.payment_method_id,
            transactions.c.user_identifier,
            transactions.c.undo_data,
            transactions.c.comment
        )
        .select_from(transactions)
        .where(transactions.c.public_id == transaction_id)
    )
    row = connection.execute(stmt).one_or_none()
    if row is None:
        raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))

    # undo any state changes related to this transaction by applying the undo
    # operations stored in "undo_data", while simultaneously calculating the
    # inverse operations (which would be needed to undo the new transaction)
    new_undo_data = {}
    if row.undo_data != '':
        try:
            for undo_op_name, value in row.undo_data.items():
                op = UndoOperation.from_db_str(undo_op_name)
                inverse_op_data = op.undo_and_get_inverse(connection, value)
                if inverse_op_data is not None:  # pragma: no cover
                    new_op, new_val = inverse_op_data
                    new_undo_data[new_op] = new_val

        except NoResultFound:
            raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))
    # The storno transaction is represented by the same transaction type
    # but inversed value.
    return _record_transaction_impl(
        connection,
        invoice,
        Money.from_db(row.value).inversed(),
        TransactionType.from_db_str(row.transaction_type),
        row.accounting_position_id,
        payment_method_id or row.payment_method_id,
        actor,
        row.user_identifier,
        undo_data=new_undo_data,
        storno_transaction=row.transaction_id,
        override_taxes=row.taxes,
        comment=row.comment
    )

def prepare_undo_transaction(
    connection: Connection,
    transaction_id: TransactionId,
    username: str,
    payment_method_id: Optional[PaymentMethodId] = None,
) -> models.PreparedUndoTransactions:
    # read the data of the transaction
    stmt = (
        select(
            transactions.c.transaction_id,
            transactions.c.public_id,
            transactions.c.value,
            transactions.c.net_value,
            transactions.c.taxes,
            transactions.c.transaction_type,
            transactions.c.accounting_position_id,
            transactions.c.payment_method_id,
            transactions.c.user_identifier,
            transactions.c.undo_data,
            transactions.c.comment,
        )
        .select_from(transactions)
        .where(transactions.c.public_id == transaction_id)
    )
    row = connection.execute(stmt).one_or_none()
    if row is None:
        raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))
    stmt = (
        insert(models.PreparedUndoTransactions)
        .values(
            transaction_id=row.transaction_id,
            value=Money.from_db(row.value).inversed().to_db(),
            taxes=row.taxes,
            transaction_type=row.transaction_type,
            accounting_position_id=row.accounting_position_id,
            payment_method_id=payment_method_id or row.payment_method_id,
            username=username,
        )
        .returning(models.PreparedUndoTransactions)
    )
    return connection.execute(stmt).mappings().one()

def get_accounting_positions_of_prepared_undo_transactions(
    connection: Connection,
    transaction_ids: List[PreparedUndoTransactionId],
) -> List[AccountingPositionId]:
    stmt = (
        select(models.PreparedUndoTransactions.accounting_position_id)
        .select_from(models.PreparedUndoTransactions)
        .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(transaction_ids))
    )
    ids = connection.execute(stmt).scalars().all()
    stmt = (
        select(models.PreparedUndoTransactions)
    )
    return [AccountingPositionId(id) for id in ids]

def get_payment_methods_of_prepared_undo_transactions(
    connection: Connection,
    transaction_ids: List[PreparedUndoTransactionId],
) -> List[PaymentMethodId]:
    stmt = (
        select(models.PreparedUndoTransactions.payment_method_id)
        .select_from(models.PreparedUndoTransactions)
        .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(transaction_ids))
    )
    ids = connection.execute(stmt).scalars().all()
    return [PaymentMethodId(id) for id in ids]

def finalize_undo_transaction(
    connection: Connection,
    prepared_undo_transaction_id: PreparedUndoTransactionId,
    undo_data: Any,
    payment_method_id: Optional[PaymentMethodId] = None,  
    invoice: Optional[Invoice] = None,
) -> Transaction:
    if payment_method_id is not None:
        stmt = (
            update(models.PreparedUndoTransactions)
            .values(payment_method_id=payment_method_id)
            .where(models.PreparedUndoTransactions.prepared_undo_transaction_id==prepared_undo_transaction_id)
        )
        result = connection.execute(stmt)
        assert result.rowcount == 1

    # undo any state changes related to this transaction by applying the undo
    # operations stored in "undo_data", while simultaneously calculating the
    # inverse operations (which would be needed to undo the new transaction)
    new_undo_data = {}
    try:
        for undo_op_name, value in undo_data.items():
            op = UndoOperation.from_db_str(undo_op_name)
            inverse_op_data = op.undo_and_get_inverse(connection, value)
            if inverse_op_data is not None:  # pragma: no cover
                new_op, new_val = inverse_op_data
                new_undo_data[new_op] = new_val

    except NoResultFound:
        raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))

    db_undo_data = {
        op.to_db_str(): val for op, val in new_undo_data.items()
    }
    stmt = (
        func.finalize_prepared_undo_transaction(
            prepared_undo_transaction_id, db_undo_data
        )
    )
    transaction_id = connection.execute(stmt).scalar()
    stmt = (
            select(
                transactions.c.public_id,
                transactions.c.transaction_id,
                transactions.c.value,
                transactions.c.net_value,
                transactions.c.taxes,
                transactions.c.transaction_type,
                transactions.c.user_identifier,
                transactions.c.timestamp,
                transactions.c.undone,
                transactions.c.storno_id,
                transactions.c.username,
                transactions.c.comment
            )
            .select_from(transactions)
            .where(transactions.c.transaction_id == transaction_id)
    )
    row = connection.execute(stmt).one()
    if invoice is not None:
        invoice.record_transaction(result)

    return Transaction.from_db(row)

def payment_method_can_payout(
    connection: Connection,
    payment_method_id: PaymentMethodId,
) -> bool | None:
    # check that the chosen payment method can handle negative prices
    stmt = (
        select(
            payment_methods.c.payment_method_id,
            payment_methods.c.name,
            payment_methods.c.can_payout,
            payment_methods.c.failure_prone,
        )
        .where(payment_methods.c.payment_method_id == payment_method_id)
    )

    row = connection.execute(stmt).mappings().first()
    if row is not None:
        return PaymentMethod.from_db(row).can_payout
    return None

def default_payout_payment_method(
    connection: Connection,
) -> PaymentMethodId | None:
    # check that the chosen payment method can handle negative prices
    stmt = (
        select(
            payment_methods.c.payment_method_id,
            payment_methods.c.name,
            payment_methods.c.can_payout,
            payment_methods.c.failure_prone,
        )
        .where(payment_methods.c.is_default_payout == True)
    )
    return PaymentMethodId(id) if (id := connection.execute(stmt).scalar()) else None

def filter_unresolved_prepared_undo_statements(
    connection: Connection,
    ids: List[PreparedUndoTransactionId]
) -> List[PreparedUndoTransactionId]:
    storno_transaction = models.Transactions.__table__.alias("storno_transaction")
    stmt = (
        select(
            models.PreparedUndoTransactions.prepared_undo_transaction_id,
        )
        .join(models.PreparedUndoTransactions.transaction)
        .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(ids))
        .where(
            ~exists(
                select(1)
                .select_from(storno_transaction)
                .where(storno_transaction.c.storno_id==models.Transactions.transaction_id))
        )
    )
    return connection.execute(stmt).scalars().all()

