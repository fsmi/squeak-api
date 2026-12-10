from typing import Any, Optional
import datetime
import enum
import uuid

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Double, Enum, ForeignKeyConstraint, Index, Integer, PrimaryKeyConstraint, String, Table, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY, HSTORE, INET
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass


class DocumentType(str, enum.Enum):
    WRITTEN = 'written'
    WRITTEN_TRANSCRIPT = 'written_transcript'
    WRITTEN_MOCK = 'written_mock'
    ORAL = 'oral'
    ORAL_REEXAM = 'oral_reexam'


class InformationBannerType(str, enum.Enum):
    ALERT = 'alert'
    INFO = 'info'
    MAINTENANCE = 'maintenance'


class OrderState(str, enum.Enum):
    PENDING = 'pending'
    PAID = 'paid'
    PRINTED = 'printed'


class PrintJobState(str, enum.Enum):
    UNKNOWN = 'unknown'
    WAITING = 'waiting'
    PENDING = 'pending'
    HELD = 'held'
    PROCESSING = 'processing'
    STOPPED = 'stopped'
    CANCELLED = 'cancelled'
    ABORTED = 'aborted'
    FINISHED = 'finished'


class Rating(str, enum.Enum):
    NEUTRAL = 'neutral'
    EXCELLENT = 'excellent'
    NEEDS_IMPROVEMENT = 'needs_improvement'


class RequestState(str, enum.Enum):
    NEW = 'new'
    REQUESTED = 'requested'
    TODO = 'todo'
    DONE = 'done'
    REJECTED = 'rejected'


class TransactionType(str, enum.Enum):
    EXAM_PRINTED = 'exam_printed'
    DEPOSIT_TAKEN = 'deposit_taken'
    DEPOSIT_RETURNED = 'deposit_returned'
    REWARD = 'reward'
    ACCOUNTING_CORRECTION = 'accounting_correction'
    DONATION = 'donation'


class UploadState(str, enum.Enum):
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'


class AccountingPositions(Base):
    __tablename__ = 'accounting_positions'
    __table_args__ = (
        PrimaryKeyConstraint('accounting_position_id', name='accounting_positions_pkey'),
        UniqueConstraint('name', name='accounting_positions_name_key')
    )

    accounting_position_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False)

    payment_method: Mapped[list['PaymentMethods']] = relationship('PaymentMethods', secondary='accounting_position_payment_method', back_populates='accounting_position')
    printer: Mapped[list['Printers']] = relationship('Printers', secondary='printer_accounting_position', back_populates='accounting_position')
    accounting_positions_ip_mapping: Mapped[list['AccountingPositionsIpMapping']] = relationship('AccountingPositionsIpMapping', back_populates='accounting_position')
    transactions: Mapped[list['Transactions']] = relationship('Transactions', back_populates='accounting_position')
    billing_points: Mapped[list['BillingPoints']] = relationship('BillingPoints', back_populates='accounting_position')
    prepared_undo_transactions: Mapped[list['PreparedUndoTransactions']] = relationship('PreparedUndoTransactions', back_populates='accounting_position')


t_active_deposits = Table(
    'active_deposits', Base.metadata,
    Column('deposit_id', Uuid),
    Column('order_id', Uuid),
    Column('user_identifier', String(255)),
    Column('created', DateTime(True)),
    Column('value', Integer),
    Column('comment', Text),
    Column('deleted', DateTime(True))
)


class Customers(Base):
    __tablename__ = 'customers'
    __table_args__ = (
        PrimaryKeyConstraint('customer_id', name='customers_pkey'),
        UniqueConstraint('identifier', name='customers_identifier_key')
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    stored_data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False, server_default=text("''::hstore"))
    last_login: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

    order: Mapped[list['Orders']] = relationship('Orders', secondary='customer_order_mapping', back_populates='customer')
    transaction: Mapped[list['Transactions']] = relationship('Transactions', secondary='customer_transactions_mapping', back_populates='customer')
    upload: Mapped[list['Uploads']] = relationship('Uploads', secondary='customer_own_upload_mapping', back_populates='customer')
    customer_order_history: Mapped[list['CustomerOrderHistory']] = relationship('CustomerOrderHistory', back_populates='customer')
    customer_exam_grade: Mapped[list['CustomerExamGrade']] = relationship('CustomerExamGrade', back_populates='customer')


class Documents(Base):
    __tablename__ = 'documents'
    __table_args__ = (
        CheckConstraint("(document_type = ANY (ARRAY['written'::document_type, 'written_transcript'::document_type, 'written_mock'::document_type])) AND data ? 'solution'::text AND ((data -> 'solution'::text) = ANY (ARRAY['official'::text, 'unofficial'::text, 'none'::text])) OR (document_type = ANY (ARRAY['oral'::document_type, 'oral_reexam'::document_type])) AND NOT data ? 'solution'::text", name='valid_document'),
        CheckConstraint('num_pages > 0 OR published_on IS NULL', name='public_requires_file'),
        CheckConstraint("semester::text ~ similar_to_escape('[0-9]{4}(W|S)S'::text)", name='semester_format'),
        PrimaryKeyConstraint('document_id', name='documents_pkey')
    )

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    exam_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    semester: Mapped[str] = mapped_column(String(6), nullable=False)
    public_comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''::text"))
    internal_comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''::text"))
    document_type: Mapped[DocumentType] = mapped_column(Enum(DocumentType, values_callable=lambda cls: [member.value for member in cls], name='document_type'), nullable=False)
    num_pages: Mapped[int] = mapped_column(Integer, nullable=False)
    downloadable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    rating: Mapped[Rating] = mapped_column(Enum(Rating, values_callable=lambda cls: [member.value for member in cls], name='rating'), nullable=False, server_default=text("'neutral'::rating"))
    last_updated: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False)
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(length=16)), nullable=False, server_default=text('(ARRAY[]::character varying[])::character varying(16)[]'))
    published_on: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    examiner: Mapped[list['Examiners']] = relationship('Examiners', secondary='document_examiner', back_populates='document')
    order: Mapped[list['Orders']] = relationship('Orders', secondary='order_document', back_populates='document')
    lecture: Mapped[list['Lectures']] = relationship('Lectures', secondary='document_lecture', back_populates='document')
    print_job: Mapped[list['PrintJobs']] = relationship('PrintJobs', secondary='print_job_documents', back_populates='document')
    customer_order_history: Mapped[list['CustomerOrderHistory']] = relationship('CustomerOrderHistory', back_populates='document')
    exam_requests: Mapped['ExamRequests'] = relationship('ExamRequests', uselist=False, back_populates='document')
    uploads: Mapped['Uploads'] = relationship('Uploads', uselist=False, back_populates='document')


t_documents_unified = Table(
    'documents_unified', Base.metadata,
    Column('file_exists', Boolean),
    Column('public', Boolean),
    Column('text', Text),
    Column('document_id', Uuid),
    Column('exam_date', Date),
    Column('semester', String(6)),
    Column('public_comment', Text),
    Column('internal_comment', Text),
    Column('document_type', Enum(DocumentType, values_callable=lambda cls: [member.value for member in cls], name='document_type')),
    Column('num_pages', Integer),
    Column('published_on', DateTime(True)),
    Column('downloadable', Boolean),
    Column('rating', Enum(Rating, values_callable=lambda cls: [member.value for member in cls], name='rating')),
    Column('last_updated', DateTime(True)),
    Column('data', HSTORE(Text())),
    Column('languages', ARRAY(String(length=16)))
)


class Examiners(Base):
    __tablename__ = 'examiners'
    __table_args__ = (
        CheckConstraint("name::text <> ''::text", name='non_empty_name'),
        PrimaryKeyConstraint('examiner_id', name='examiners_pkey'),
        UniqueConstraint('name', 'prename', 'institute', name='examiners_name_prename_institute_key')
    )

    examiner_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    prename: Mapped[str] = mapped_column(String(255), nullable=False, server_default=text("''::character varying"))
    institute: Mapped[str] = mapped_column(String(255), nullable=False, server_default=text("''::character varying"))
    validated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))

    document: Mapped[list['Documents']] = relationship('Documents', secondary='document_examiner', back_populates='examiner')


class Faculties(Base):
    __tablename__ = 'faculties'
    __table_args__ = (
        CheckConstraint("name::text <> ''::text", name='non_empty_name'),
        PrimaryKeyConstraint('faculty_id', name='faculties_pkey'),
        UniqueConstraint('name', name='faculties_name_key')
    )

    faculty_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    lectures: Mapped[list['Lectures']] = relationship('Lectures', back_populates='faculty')


class InformationBanner(Base):
    __tablename__ = 'information_banner'
    __table_args__ = (
        PrimaryKeyConstraint('banner_id', name='information_banner_pkey'),
    )

    banner_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    creation_time: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    start_time: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    kind: Mapped[InformationBannerType] = mapped_column(Enum(InformationBannerType, values_callable=lambda cls: [member.value for member in cls], name='information_banner_type'), nullable=False, server_default=text("'info'::information_banner_type"))
    end_time: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    visible_after: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    information_banner_content: Mapped[list['InformationBannerContent']] = relationship('InformationBannerContent', back_populates='banner')


t_order_examiner = Table(
    'order_examiner', Base.metadata,
    Column('order_id', Uuid),
    Column('examiner_id', Uuid)
)


t_order_lecture = Table(
    'order_lecture', Base.metadata,
    Column('order_id', Uuid),
    Column('lecture_id', Uuid)
)


class Orders(Base):
    __tablename__ = 'orders'
    __table_args__ = (
        CheckConstraint("user_identifier::text <> ''::text", name='non_empty_identifier'),
        PrimaryKeyConstraint('order_id', name='orders_pkey')
    )

    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    state: Mapped[OrderState] = mapped_column(Enum(OrderState, values_callable=lambda cls: [member.value for member in cls], name='order_state'), nullable=False, server_default=text("'pending'::order_state"))
    created: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    last_updated: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    user_identifier: Mapped[Optional[str]] = mapped_column(String(255))

    customer: Mapped[list['Customers']] = relationship('Customers', secondary='customer_order_mapping', back_populates='order')
    document: Mapped[list['Documents']] = relationship('Documents', secondary='order_document', back_populates='order')
    deposits: Mapped[list['Deposits']] = relationship('Deposits', back_populates='order')


class PaymentMethods(Base):
    __tablename__ = 'payment_methods'
    __table_args__ = (
        PrimaryKeyConstraint('payment_method_id', name='payment_methods_pkey'),
        UniqueConstraint('name', name='payment_methods_name_key'),
        Index('unique_default_payment_method', 'is_default', postgresql_where='is_default', unique=True),
        Index('unique_default_payout_method', 'is_default_payout', postgresql_where='is_default_payout', unique=True)
    )

    payment_method_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False)
    data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False)
    can_payout: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    failure_prone: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    is_default_payout: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))

    accounting_position: Mapped[list['AccountingPositions']] = relationship('AccountingPositions', secondary='accounting_position_payment_method', back_populates='payment_method')
    transactions: Mapped[list['Transactions']] = relationship('Transactions', back_populates='payment_method')
    prepared_undo_transactions: Mapped[list['PreparedUndoTransactions']] = relationship('PreparedUndoTransactions', back_populates='payment_method')


class Printers(Base):
    __tablename__ = 'printers'
    __table_args__ = (
        PrimaryKeyConstraint('printer_id', name='printers_pkey'),
        UniqueConstraint('display_name', name='printers_display_name_key')
    )

    printer_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False)

    accounting_position: Mapped[list['AccountingPositions']] = relationship('AccountingPositions', secondary='printer_accounting_position', back_populates='printer')
    print_jobs: Mapped[list['PrintJobs']] = relationship('PrintJobs', back_populates='printer')


t_stats_fotd = Table(
    'stats_fotd', Base.metadata,
    Column('username', Text),
    Column('total', BigInteger)
)


t_stats_fotm = Table(
    'stats_fotm', Base.metadata,
    Column('username', Text),
    Column('total', BigInteger)
)


t_stats_fotw = Table(
    'stats_fotw', Base.metadata,
    Column('username', Text),
    Column('total', BigInteger)
)


t_stats_foty = Table(
    'stats_foty', Base.metadata,
    Column('username', Text),
    Column('total', BigInteger)
)


t_stats_transactions_by_user_daily = Table(
    'stats_transactions_by_user_daily', Base.metadata,
    Column('username', Text),
    Column('day', Date),
    Column('total', BigInteger)
)


t_stats_transactions_by_user_monthly = Table(
    'stats_transactions_by_user_monthly', Base.metadata,
    Column('username', Text),
    Column('month', Date),
    Column('total', BigInteger)
)


t_stats_transactions_by_user_weekly = Table(
    'stats_transactions_by_user_weekly', Base.metadata,
    Column('username', Text),
    Column('week', Date),
    Column('total', BigInteger)
)


t_stats_transactions_by_user_yearly = Table(
    'stats_transactions_by_user_yearly', Base.metadata,
    Column('username', Text),
    Column('year', Date),
    Column('total', BigInteger)
)


t_transactions_net_val = Table(
    'transactions_net_val', Base.metadata,
    Column('net_value', Integer),
    Column('undone', Boolean),
    Column('transaction_id', Integer),
    Column('public_id', Uuid),
    Column('timestamp', DateTime(True)),
    Column('value', Integer),
    Column('taxes', Integer),
    Column('transaction_type', Enum(TransactionType, values_callable=lambda cls: [member.value for member in cls], name='transaction_type')),
    Column('accounting_position_id', Uuid),
    Column('payment_method_id', Uuid),
    Column('user_identifier', String(255)),
    Column('username', Text),
    Column('storno_id', Integer),
    Column('undo_data', HSTORE(Text())),
    Column('comment', Text)
)


t_unhandled_failed_print_jobs = Table(
    'unhandled_failed_print_jobs', Base.metadata,
    Column('print_job_id', Uuid),
    Column('job_state', Enum(PrintJobState, values_callable=lambda cls: [member.value for member in cls], name='print_job_state')),
    Column('created', DateTime(True)),
    Column('username', Text),
    Column('printer_id', Uuid),
    Column('print_job_data', Text)
)


t_upload_lecture = Table(
    'upload_lecture', Base.metadata,
    Column('upload_id', Uuid),
    Column('lecture_id', Uuid)
)


t_uploads_unified = Table(
    'uploads_unified', Base.metadata,
    Column('upload_id', Uuid),
    Column('document_id', Uuid),
    Column('deposit_id', Uuid),
    Column('state', Enum(UploadState, values_callable=lambda cls: [member.value for member in cls], name='upload_state')),
    Column('created', DateTime(True)),
    Column('deposit_available', Boolean),
    Column('reward_available', Boolean),
    Column('assigned_user', Text),
    Column('user_identifier', String(255))
)


class Users(Base):
    __tablename__ = 'users'
    __table_args__ = (
        PrimaryKeyConstraint('username', name='users_pkey'),
    )

    username: Mapped[str] = mapped_column(Text, primary_key=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    stored_data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False, server_default=text("''::hstore"))
    last_login: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

    exam_requests: Mapped[list['ExamRequests']] = relationship('ExamRequests', back_populates='users')
    print_jobs: Mapped[list['PrintJobs']] = relationship('PrintJobs', back_populates='users')
    transactions: Mapped[list['Transactions']] = relationship('Transactions', back_populates='users')
    prepared_undo_transactions: Mapped[list['PreparedUndoTransactions']] = relationship('PreparedUndoTransactions', back_populates='users')
    uploads: Mapped[list['Uploads']] = relationship('Uploads', back_populates='users')


t_accounting_position_payment_method = Table(
    'accounting_position_payment_method', Base.metadata,
    Column('accounting_position_id', Uuid, primary_key=True),
    Column('payment_method_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['accounting_position_id'], ['accounting_positions.accounting_position_id'], name='accounting_position_payment_method_accounting_position_id_fkey'),
    ForeignKeyConstraint(['payment_method_id'], ['payment_methods.payment_method_id'], name='accounting_position_payment_method_payment_method_id_fkey'),
    PrimaryKeyConstraint('accounting_position_id', 'payment_method_id', name='accounting_position_payment_method_pkey')
)


class AccountingPositionsIpMapping(Base):
    __tablename__ = 'accounting_positions_ip_mapping'
    __table_args__ = (
        ForeignKeyConstraint(['accounting_position_id'], ['accounting_positions.accounting_position_id'], name='accounting_positions_ip_mapping_accounting_position_id_fkey'),
        PrimaryKeyConstraint('ip_address', name='accounting_positions_ip_mapping_pkey')
    )

    ip_address: Mapped[Any] = mapped_column(INET, primary_key=True)
    accounting_position_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    accounting_position: Mapped[Optional['AccountingPositions']] = relationship('AccountingPositions', back_populates='accounting_positions_ip_mapping')


class CustomerOrderHistory(Base):
    __tablename__ = 'customer_order_history'
    __table_args__ = (
        ForeignKeyConstraint(['customer_id'], ['customers.customer_id'], name='customer_order_history_customer_id_fkey'),
        ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='customer_order_history_document_id_fkey'),
        PrimaryKeyConstraint('order_history_id', name='customer_order_history_pkey')
    )

    order_history_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    semester: Mapped[str] = mapped_column(String(6), nullable=False)
    pages: Mapped[int] = mapped_column(Integer, nullable=False)
    bought_on: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    tag: Mapped[str] = mapped_column(String(255), nullable=False)
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    customer: Mapped['Customers'] = relationship('Customers', back_populates='customer_order_history')
    document: Mapped[Optional['Documents']] = relationship('Documents', back_populates='customer_order_history')
    customer_order_history_examiners: Mapped[list['CustomerOrderHistoryExaminers']] = relationship('CustomerOrderHistoryExaminers', back_populates='order_history')
    customer_order_history_lectures: Mapped[list['CustomerOrderHistoryLectures']] = relationship('CustomerOrderHistoryLectures', back_populates='order_history')


t_customer_order_mapping = Table(
    'customer_order_mapping', Base.metadata,
    Column('customer_id', Uuid, primary_key=True),
    Column('order_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['customer_id'], ['customers.customer_id'], name='customer_order_mapping_customer_id_fkey'),
    ForeignKeyConstraint(['order_id'], ['orders.order_id'], name='customer_order_mapping_order_id_fkey'),
    PrimaryKeyConstraint('customer_id', 'order_id', name='customer_order_mapping_pkey')
)


class Deposits(Base):
    __tablename__ = 'deposits'
    __table_args__ = (
        CheckConstraint("user_identifier::text <> ''::text", name='non_empty_identifier'),
        ForeignKeyConstraint(['order_id'], ['orders.order_id'], ondelete='SET NULL', name='deposits_order_id_fkey'),
        PrimaryKeyConstraint('deposit_id', name='deposits_pkey')
    )

    deposit_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    user_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    created: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''::text"))
    order_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    deleted: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    order: Mapped[Optional['Orders']] = relationship('Orders', back_populates='deposits')
    lecture: Mapped[list['Lectures']] = relationship('Lectures', secondary='deposit_lecture', back_populates='deposit')
    uploads: Mapped[Optional['Uploads']] = relationship('Uploads', uselist=False, back_populates='deposit')


t_document_examiner = Table(
    'document_examiner', Base.metadata,
    Column('document_id', Uuid, primary_key=True),
    Column('examiner_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='document_examiner_document_id_fkey'),
    ForeignKeyConstraint(['examiner_id'], ['examiners.examiner_id'], name='document_examiner_examiner_id_fkey'),
    PrimaryKeyConstraint('document_id', 'examiner_id', name='document_examiner_pkey')
)


class ExamRequests(Base):
    __tablename__ = 'exam_requests'
    __table_args__ = (
        ForeignKeyConstraint(['assigned_user'], ['users.username'], name='exam_requests_assigned_user_fkey'),
        ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='exam_requests_document_id_fkey'),
        PrimaryKeyConstraint('request_id', name='exam_requests_pkey'),
        UniqueConstraint('document_id', name='exam_requests_document_id_key')
    )

    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    state: Mapped[RequestState] = mapped_column(Enum(RequestState, values_callable=lambda cls: [member.value for member in cls], name='request_state'), nullable=False, server_default=text("'new'::request_state"))
    created: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    assigned_user: Mapped[Optional[str]] = mapped_column(Text)

    users: Mapped[Optional['Users']] = relationship('Users', back_populates='exam_requests')
    document: Mapped['Documents'] = relationship('Documents', back_populates='exam_requests')


class InformationBannerContent(Base):
    __tablename__ = 'information_banner_content'
    __table_args__ = (
        ForeignKeyConstraint(['banner_id'], ['information_banner.banner_id'], name='information_banner_content_banner_id_fkey'),
        PrimaryKeyConstraint('banner_id', 'language_code', name='information_banner_content_pkey')
    )

    banner_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    language_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text)

    banner: Mapped['InformationBanner'] = relationship('InformationBanner', back_populates='information_banner_content')


class Lectures(Base):
    __tablename__ = 'lectures'
    __table_args__ = (
        CheckConstraint("name::text <> ''::text", name='non_empty_name'),
        ForeignKeyConstraint(['faculty_id'], ['faculties.faculty_id'], name='lectures_faculty_id_fkey'),
        PrimaryKeyConstraint('lecture_id', name='lectures_pkey'),
        UniqueConstraint('name', name='lectures_name_key')
    )

    lecture_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''::text"))
    validated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    faculty_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)

    document: Mapped[list['Documents']] = relationship('Documents', secondary='document_lecture', back_populates='lecture')
    deposit: Mapped[list['Deposits']] = relationship('Deposits', secondary='deposit_lecture', back_populates='lecture')
    faculty: Mapped['Faculties'] = relationship('Faculties', back_populates='lectures')
    exam_grade_statistics: Mapped[list['ExamGradeStatistics']] = relationship('ExamGradeStatistics', back_populates='lectures')
    lecture_alias: Mapped[list['LectureAlias']] = relationship('LectureAlias', back_populates='lecture')


t_order_document = Table(
    'order_document', Base.metadata,
    Column('order_id', Uuid, primary_key=True),
    Column('document_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='order_document_document_id_fkey'),
    ForeignKeyConstraint(['order_id'], ['orders.order_id'], name='order_document_order_id_fkey'),
    PrimaryKeyConstraint('order_id', 'document_id', name='order_document_pkey')
)


class PrintJobs(Base):
    __tablename__ = 'print_jobs'
    __table_args__ = (
        ForeignKeyConstraint(['printer_id'], ['printers.printer_id'], name='print_jobs_printer_id_fkey'),
        ForeignKeyConstraint(['username'], ['users.username'], name='print_jobs_username_fkey'),
        PrimaryKeyConstraint('print_job_id', name='print_jobs_pkey')
    )

    print_job_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    job_state: Mapped[PrintJobState] = mapped_column(Enum(PrintJobState, values_callable=lambda cls: [member.value for member in cls], name='print_job_state'), nullable=False, server_default=text("'waiting'::print_job_state"))
    created: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    username: Mapped[str] = mapped_column(Text, nullable=False)
    printer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    print_job_data: Mapped[Optional[str]] = mapped_column(Text)

    document: Mapped[list['Documents']] = relationship('Documents', secondary='print_job_documents', back_populates='print_job')
    printer: Mapped['Printers'] = relationship('Printers', back_populates='print_jobs')
    users: Mapped['Users'] = relationship('Users', back_populates='print_jobs')
    transaction: Mapped[list['Transactions']] = relationship('Transactions', secondary='print_job_transactions', back_populates='print_job')
    prepared_undo_transaction: Mapped[list['PreparedUndoTransactions']] = relationship('PreparedUndoTransactions', secondary='print_jobs_undo_transactions', back_populates='print_job')


t_printer_accounting_position = Table(
    'printer_accounting_position', Base.metadata,
    Column('printer_id', Uuid, primary_key=True),
    Column('accounting_position_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['accounting_position_id'], ['accounting_positions.accounting_position_id'], name='printer_accounting_position_accounting_position_id_fkey'),
    ForeignKeyConstraint(['printer_id'], ['printers.printer_id'], name='printer_accounting_position_printer_id_fkey'),
    PrimaryKeyConstraint('printer_id', 'accounting_position_id', name='printer_accounting_position_pkey')
)


class Transactions(Base):
    __tablename__ = 'transactions'
    __table_args__ = (
        CheckConstraint('storno_id IS NULL OR storno_id < transaction_id', name='storno_must_be_backwards'),
        CheckConstraint("user_identifier::text <> ''::text", name='non_empty_identifier'),
        ForeignKeyConstraint(['accounting_position_id'], ['accounting_positions.accounting_position_id'], name='transactions_accounting_position_id_fkey'),
        ForeignKeyConstraint(['payment_method_id'], ['payment_methods.payment_method_id'], name='transactions_payment_method_id_fkey'),
        ForeignKeyConstraint(['storno_id'], ['transactions.transaction_id'], name='transactions_storno_id_fkey'),
        ForeignKeyConstraint(['username'], ['users.username'], name='transactions_username_fkey'),
        PrimaryKeyConstraint('transaction_id', name='transactions_pkey'),
        UniqueConstraint('public_id', name='transactions_public_id_key'),
        UniqueConstraint('storno_id', name='transactions_storno_id_key'),
        Index('transactions_timestamp', 'timestamp')
    )

    transaction_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    taxes: Mapped[int] = mapped_column(Integer, nullable=False)
    transaction_type: Mapped[TransactionType] = mapped_column(Enum(TransactionType, values_callable=lambda cls: [member.value for member in cls], name='transaction_type'), nullable=False)
    accounting_position_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    undo_data: Mapped[Any] = mapped_column(HSTORE(Text()), nullable=False)
    public_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, server_default=text('gen_random_uuid()'))
    payment_method_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    user_identifier: Mapped[Optional[str]] = mapped_column(String(255))
    username: Mapped[Optional[str]] = mapped_column(Text)
    storno_id: Mapped[Optional[int]] = mapped_column(Integer)
    comment: Mapped[Optional[str]] = mapped_column(Text)

    print_job: Mapped[list['PrintJobs']] = relationship('PrintJobs', secondary='print_job_transactions', back_populates='transaction')
    customer: Mapped[list['Customers']] = relationship('Customers', secondary='customer_transactions_mapping', back_populates='transaction')
    accounting_position: Mapped['AccountingPositions'] = relationship('AccountingPositions', back_populates='transactions')
    payment_method: Mapped[Optional['PaymentMethods']] = relationship('PaymentMethods', back_populates='transactions')
    storno: Mapped[Optional['Transactions']] = relationship('Transactions', uselist=False, remote_side=[transaction_id], back_populates='storno_reverse')
    storno_reverse: Mapped[Optional['Transactions']] = relationship('Transactions', uselist=False, remote_side=[storno_id], back_populates='storno')
    users: Mapped[Optional['Users']] = relationship('Users', back_populates='transactions')
    billing_points: Mapped[list['BillingPoints']] = relationship('BillingPoints', back_populates='transactions')
    prepared_undo_transactions_created_transaction: Mapped[list['PreparedUndoTransactions']] = relationship('PreparedUndoTransactions', foreign_keys='[PreparedUndoTransactions.created_transaction]', back_populates='transactions')
    prepared_undo_transactions_transaction: Mapped[list['PreparedUndoTransactions']] = relationship('PreparedUndoTransactions', foreign_keys='[PreparedUndoTransactions.transaction_id]', back_populates='transaction')
    customer_order_history: Mapped[list['CustomerOrderHistory']] = relationship('CustomerOrderHistory', back_populates='transaction')


class BillingPoints(Base):
    __tablename__ = 'billing_points'
    __table_args__ = (
        ForeignKeyConstraint(['accounting_position_id'], ['accounting_positions.accounting_position_id'], name='billing_points_accounting_position_id_fkey'),
        ForeignKeyConstraint(['newest_transaction'], ['transactions.transaction_id'], name='billing_points_newest_transaction_fkey'),
        PrimaryKeyConstraint('billing_point_id', name='billing_points_pkey')
    )

    billing_point_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    accounting_position_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    timestamp: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    newest_transaction: Mapped[Optional[int]] = mapped_column(Integer)

    accounting_position: Mapped['AccountingPositions'] = relationship('AccountingPositions', back_populates='billing_points')
    transactions: Mapped[Optional['Transactions']] = relationship('Transactions', back_populates='billing_points')


class CustomerOrderHistoryExaminers(Base):
    __tablename__ = 'customer_order_history_examiners'
    __table_args__ = (
        ForeignKeyConstraint(['order_history_id'], ['customer_order_history.order_history_id'], name='customer_order_history_examiners_order_history_id_fkey'),
        PrimaryKeyConstraint('order_history_id', 'examiner_name', name='customer_order_history_examiners_pkey')
    )

    order_history_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    examiner_name: Mapped[str] = mapped_column(Text, primary_key=True)

    order_history: Mapped['CustomerOrderHistory'] = relationship('CustomerOrderHistory', back_populates='customer_order_history_examiners')


class CustomerOrderHistoryLectures(Base):
    __tablename__ = 'customer_order_history_lectures'
    __table_args__ = (
        ForeignKeyConstraint(['order_history_id'], ['customer_order_history.order_history_id'], name='customer_order_history_lectures_order_history_id_fkey'),
        PrimaryKeyConstraint('order_history_id', 'lecture_name', name='customer_order_history_lectures_pkey')
    )

    order_history_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    lecture_name: Mapped[str] = mapped_column(Text, primary_key=True)

    order_history: Mapped['CustomerOrderHistory'] = relationship('CustomerOrderHistory', back_populates='customer_order_history_lectures')


t_customer_transactions_mapping = Table(
    'customer_transactions_mapping', Base.metadata,
    Column('customer_id', Uuid, primary_key=True),
    Column('transaction_id', Integer, primary_key=True),
    ForeignKeyConstraint(['customer_id'], ['customers.customer_id'], name='customer_transactions_mapping_customer_id_fkey'),
    ForeignKeyConstraint(['transaction_id'], ['transactions.transaction_id'], name='customer_transactions_mapping_transaction_id_fkey'),
    PrimaryKeyConstraint('customer_id', 'transaction_id', name='customer_transactions_mapping_pkey')
)


t_deposit_lecture = Table(
    'deposit_lecture', Base.metadata,
    Column('deposit_id', Uuid, primary_key=True),
    Column('lecture_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['deposit_id'], ['deposits.deposit_id'], name='deposit_lecture_deposit_id_fkey'),
    ForeignKeyConstraint(['lecture_id'], ['lectures.lecture_id'], name='deposit_lecture_lecture_id_fkey'),
    PrimaryKeyConstraint('deposit_id', 'lecture_id', name='deposit_lecture_pkey')
)


t_document_lecture = Table(
    'document_lecture', Base.metadata,
    Column('document_id', Uuid, primary_key=True),
    Column('lecture_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='document_lecture_document_id_fkey'),
    ForeignKeyConstraint(['lecture_id'], ['lectures.lecture_id'], name='document_lecture_lecture_id_fkey'),
    PrimaryKeyConstraint('document_id', 'lecture_id', name='document_lecture_pkey')
)


class ExamGradeStatistics(Base):
    __tablename__ = 'exam_grade_statistics'
    __table_args__ = (
        ForeignKeyConstraint(['lecture'], ['lectures.lecture_id'], name='exam_grade_statistics_lecture_fkey'),
        PrimaryKeyConstraint('statistics_id', name='exam_grade_statistics_pkey')
    )

    statistics_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    lecture: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    semester: Mapped[str] = mapped_column(String(6), nullable=False)
    passed_points: Mapped[Optional[float]] = mapped_column(Double(53))
    pass_rate: Mapped[Optional[float]] = mapped_column(Double(53))
    max_points: Mapped[Optional[float]] = mapped_column(Double(53))
    participants: Mapped[Optional[int]] = mapped_column(Integer)

    lectures: Mapped['Lectures'] = relationship('Lectures', back_populates='exam_grade_statistics')
    customer_exam_grade: Mapped[list['CustomerExamGrade']] = relationship('CustomerExamGrade', back_populates='statistics')


class LectureAlias(Base):
    __tablename__ = 'lecture_alias'
    __table_args__ = (
        CheckConstraint("alias::text <> ''::text", name='non_empty_alias'),
        ForeignKeyConstraint(['lecture_id'], ['lectures.lecture_id'], name='lecture_alias_lecture_id_fkey'),
        PrimaryKeyConstraint('lecture_id', 'alias', name='lecture_alias_pkey'),
        UniqueConstraint('alias', name='lecture_alias_alias_key')
    )

    lecture_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    alias: Mapped[str] = mapped_column(String(255), primary_key=True)

    lecture: Mapped['Lectures'] = relationship('Lectures', back_populates='lecture_alias')


class PreparedUndoTransactions(Base):
    __tablename__ = 'prepared_undo_transactions'
    __table_args__ = (
        ForeignKeyConstraint(['accounting_position_id'], ['accounting_positions.accounting_position_id'], name='prepared_undo_transactions_accounting_position_id_fkey'),
        ForeignKeyConstraint(['created_transaction'], ['transactions.transaction_id'], name='prepared_undo_transactions_created_transaction_fkey'),
        ForeignKeyConstraint(['payment_method_id'], ['payment_methods.payment_method_id'], name='prepared_undo_transactions_payment_method_id_fkey'),
        ForeignKeyConstraint(['transaction_id'], ['transactions.transaction_id'], name='prepared_undo_transactions_transaction_id_fkey'),
        ForeignKeyConstraint(['username'], ['users.username'], name='prepared_undo_transactions_username_fkey'),
        PrimaryKeyConstraint('prepared_undo_transaction_id', name='prepared_undo_transactions_pkey')
    )

    prepared_undo_transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    transaction_id: Mapped[int] = mapped_column(Integer, nullable=False)
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    taxes: Mapped[int] = mapped_column(Integer, nullable=False)
    transaction_type: Mapped[TransactionType] = mapped_column(Enum(TransactionType, values_callable=lambda cls: [member.value for member in cls], name='transaction_type'), nullable=False)
    accounting_position_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_transaction: Mapped[Optional[int]] = mapped_column(Integer)
    payment_method_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    username: Mapped[Optional[str]] = mapped_column(Text)

    accounting_position: Mapped['AccountingPositions'] = relationship('AccountingPositions', back_populates='prepared_undo_transactions')
    transactions: Mapped[Optional['Transactions']] = relationship('Transactions', foreign_keys=[created_transaction], back_populates='prepared_undo_transactions_created_transaction')
    payment_method: Mapped[Optional['PaymentMethods']] = relationship('PaymentMethods', back_populates='prepared_undo_transactions')
    transaction: Mapped['Transactions'] = relationship('Transactions', foreign_keys=[transaction_id], back_populates='prepared_undo_transactions_transaction')
    users: Mapped[Optional['Users']] = relationship('Users', back_populates='prepared_undo_transactions')
    print_job: Mapped[list['PrintJobs']] = relationship('PrintJobs', secondary='print_jobs_undo_transactions', back_populates='prepared_undo_transaction')


t_print_job_documents = Table(
    'print_job_documents', Base.metadata,
    Column('print_job_id', Uuid, primary_key=True),
    Column('document_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='print_job_documents_document_id_fkey'),
    ForeignKeyConstraint(['print_job_id'], ['print_jobs.print_job_id'], name='print_job_documents_print_job_id_fkey'),
    PrimaryKeyConstraint('print_job_id', 'document_id', name='print_job_documents_pkey')
)


t_print_job_transactions = Table(
    'print_job_transactions', Base.metadata,
    Column('print_job_id', Uuid, primary_key=True),
    Column('transaction_id', Integer, primary_key=True),
    ForeignKeyConstraint(['print_job_id'], ['print_jobs.print_job_id'], name='print_job_transactions_print_job_id_fkey'),
    ForeignKeyConstraint(['transaction_id'], ['transactions.transaction_id'], name='print_job_transactions_transaction_id_fkey'),
    PrimaryKeyConstraint('print_job_id', 'transaction_id', name='print_job_transactions_pkey')
)


class Uploads(Base):
    __tablename__ = 'uploads'
    __table_args__ = (
        CheckConstraint('deposit_id IS NULL OR user_identifier IS NULL', name='valid_upload'),
        CheckConstraint("user_identifier::text <> ''::text", name='non_empty_identifier'),
        ForeignKeyConstraint(['assigned_user'], ['users.username'], name='uploads_assigned_user_fkey'),
        ForeignKeyConstraint(['deposit_id'], ['deposits.deposit_id'], ondelete='SET NULL', name='uploads_deposit_id_fkey'),
        ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='uploads_document_id_fkey'),
        PrimaryKeyConstraint('upload_id', name='uploads_pkey'),
        UniqueConstraint('deposit_id', name='uploads_deposit_id_key'),
        UniqueConstraint('document_id', name='uploads_document_id_key')
    )

    upload_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    state: Mapped[UploadState] = mapped_column(Enum(UploadState, values_callable=lambda cls: [member.value for member in cls], name='upload_state'), nullable=False, server_default=text("'pending'::upload_state"))
    created: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    deposit_available: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    reward_available: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    deposit_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    user_identifier: Mapped[Optional[str]] = mapped_column(String(255))
    assigned_user: Mapped[Optional[str]] = mapped_column(Text)

    customer: Mapped[list['Customers']] = relationship('Customers', secondary='customer_own_upload_mapping', back_populates='upload')
    users: Mapped[Optional['Users']] = relationship('Users', back_populates='uploads')
    deposit: Mapped[Optional['Deposits']] = relationship('Deposits', back_populates='uploads')
    document: Mapped['Documents'] = relationship('Documents', back_populates='uploads')
    customer_order_history: Mapped[list['CustomerOrderHistory']] = relationship('CustomerOrderHistory', back_populates='upload')


t_print_jobs_undo_transactions = Table(
    'print_jobs_undo_transactions', Base.metadata,
    Column('print_job_id', Uuid, primary_key=True),
    Column('prepared_undo_transaction_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['prepared_undo_transaction_id'], ['prepared_undo_transactions.prepared_undo_transaction_id'], name='print_jobs_undo_transactions_prepared_undo_transaction_id_fkey'),
    ForeignKeyConstraint(['print_job_id'], ['print_jobs.print_job_id'], name='print_jobs_undo_transactions_print_job_id_fkey'),
    PrimaryKeyConstraint('print_job_id', 'prepared_undo_transaction_id', name='print_jobs_undo_transactions_pkey')
)


class CustomerOrderHistory(Base):
    __tablename__ = 'customer_order_history'
    __table_args__ = (
        ForeignKeyConstraint(['customer_id'], ['customers.customer_id'], name='customer_order_history_customer_id_fkey'),
        ForeignKeyConstraint(['document_id'], ['documents.document_id'], name='customer_order_history_document_id_fkey'),
        ForeignKeyConstraint(['upload_id'], ['uploads.upload_id'], name='customer_order_history_upload_id_fkey'),
        PrimaryKeyConstraint('order_history_id', name='customer_order_history_pkey')
    )

    order_history_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    semester: Mapped[str] = mapped_column(String(6), nullable=False)
    pages: Mapped[int] = mapped_column(Integer, nullable=False)
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    upload_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    customer: Mapped['Customers'] = relationship('Customers', back_populates='customer_order_history')
    document: Mapped[Optional['Documents']] = relationship('Documents', back_populates='customer_order_history')
    upload: Mapped[Optional['Uploads']] = relationship('Uploads', back_populates='customer_order_history')
    customer_order_history_examiners: Mapped[list['CustomerOrderHistoryExaminers']] = relationship('CustomerOrderHistoryExaminers', back_populates='order_history')
    customer_order_history_lectures: Mapped[list['CustomerOrderHistoryLectures']] = relationship('CustomerOrderHistoryLectures', back_populates='order_history')


class CustomerExamGrade(Base):
    __tablename__ = 'customer_exam_grade'
    __table_args__ = (
        ForeignKeyConstraint(['customer_id'], ['customers.customer_id'], name='customer_exam_grade_customer_id_fkey'),
        ForeignKeyConstraint(['statistics_id'], ['exam_grade_statistics.statistics_id'], name='customer_exam_grade_statistics_id_fkey'),
        PrimaryKeyConstraint('customer_id', 'statistics_id', name='customer_exam_grade_pkey')
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    statistics_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    grade: Mapped[float] = mapped_column(Double(53), nullable=False)
    points: Mapped[float] = mapped_column(Double(53), nullable=False)

    customer: Mapped['Customers'] = relationship('Customers', back_populates='customer_exam_grade')
    statistics: Mapped['ExamGradeStatistics'] = relationship('ExamGradeStatistics', back_populates='customer_exam_grade')


t_customer_own_upload_mapping = Table(
    'customer_own_upload_mapping', Base.metadata,
    Column('customer_id', Uuid, primary_key=True),
    Column('upload_id', Uuid, primary_key=True),
    ForeignKeyConstraint(['customer_id'], ['customers.customer_id'], name='customer_own_upload_mapping_customer_id_fkey'),
    ForeignKeyConstraint(['upload_id'], ['uploads.upload_id'], name='customer_own_upload_mapping_upload_id_fkey'),
    PrimaryKeyConstraint('customer_id', 'upload_id', name='customer_own_upload_mapping_pkey')
)


class DistributionPercentiles(ExamGradeStatistics):
    __tablename__ = 'distribution_percentiles'
    __table_args__ = (
        ForeignKeyConstraint(['statistics_id'], ['exam_grade_statistics.statistics_id'], name='distribution_percentiles_statistics_id_fkey'),
        PrimaryKeyConstraint('statistics_id', name='distribution_percentiles_pkey')
    )

    statistics_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    percentile: Mapped[float] = mapped_column(Double(53), nullable=False)
    entries: Mapped[int] = mapped_column(Integer, nullable=False)
    empirical: Mapped[Optional[bool]] = mapped_column(Boolean)


class ExamGradeDistribution(ExamGradeStatistics):
    __tablename__ = 'exam_grade_distribution'
    __table_args__ = (
        ForeignKeyConstraint(['statistics_id'], ['exam_grade_statistics.statistics_id'], name='exam_grade_distribution_statistics_id_fkey'),
        PrimaryKeyConstraint('statistics_id', name='exam_grade_distribution_pkey')
    )

    statistics_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    grade: Mapped[float] = mapped_column(Double(53), nullable=False)
    points: Mapped[float] = mapped_column(Double(53), nullable=False)
    empirical: Mapped[Optional[bool]] = mapped_column(Boolean)
