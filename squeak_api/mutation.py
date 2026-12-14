"""
Defines the mutation endpoints. Note that only the signature and documentation
of the endpoints is defined here, while the actual implementation is done in
the :code:`mutation_impl` module.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Annotated, Any, List, Optional, Union
from uuid import UUID

import strawberry
from strawberry.types import Info
from squeak_api import cfg, database

from .accounting import (BillingPoint, DepositConfiscationResult, Transaction, 
                         TransactionList, FinalizePrintJobTransactions)
from .auth import Credentials, KeyValueInput, User, User
from .context import GQLContext
from .document import (DocumentInput, DocumentUpdateInput, Examiner,
                       ExaminerInput, ExaminerUpdateInput, Lecture,
                       LectureInput, LectureUpdateInput, OralExam, Preview,
                       RestrictedDocumentInput, RestrictedDocumentUpdateInput,
                       WrittenExam)
from .error import TransactionAbortedError, UserError, ExplicitError
from .information_banner import InformationBanner, InformationBannerTextInput, InformationBannerType
from .mutation_impl import (core_data, exam_requests, finance, login, orders,
                            transactions, uploads, information_banner)
from .order import (Deposit, DepositInput, DepositUpdateInput, DocumentUpload,
                    ExamRequest, Order, RequestState, ReturnDepositInput,
                    UploadStateInput)
from .printing import PrintJob, query_print_job_by_id
from .permission import Permission
from .scalars import (AccountingPositionId, BillingPointId, DepositId,
                      DocumentId, ExaminerId, FacultyId, InformationBannerId, LectureId, Money,
                      OrderId, PaymentMethodId, PrinterId, RequestId,
                      TransactionId, Upload, UploadId, PrintJobId, PreparedUndoTransactionId, 
                      AuthProviderId, UserId)
from .utils.gql_annotations import gql_mutation, gql_type

@gql_type
class DocumentIdList:
    """
    A list of document Ids. Needed for endpoints that return either multiple
    DocumentIds or an error, as lists can not be used directly in GQL unions.
    """

    def __init__(self, document_ids: List[DocumentId]):
        self.document_ids = document_ids

    document_ids: List[DocumentId]

# similar to scalars, strawberry unions are not recognized by mypy,
# thus we need 'Any'
LectureResult: Any = Annotated[
    Union[Lecture, *core_data.lecture_errors],
    strawberry.union("LectureResult"),
]
ValidateLecture: Any = Annotated[
    Union[Lecture, *core_data.validate_errors],
    strawberry.union("ValidateLecture"),
]
DeleteLectureResult: Any = Annotated[
    Union[Lecture, *core_data.delete_lecture_errors],
    strawberry.union("DeleteLectureResult"),
]
MergeLecturesResult: Any = Annotated[
    Union[Lecture, *core_data.merge_errors],
    strawberry.union("MergeLecturesResult"),
]
CreateExaminerResult: Any = Annotated[
    Union[Examiner, *core_data.create_examiner_errors],
    strawberry.union("CreateExaminerResult"),
]
UpdateExaminerResult: Any = Annotated[
    Union[Examiner, *core_data.update_examiner_errors],
    strawberry.union("UpdateExaminerResult"),
]
ValidateExaminer: Any = Annotated[
    Union[Examiner, *core_data.validate_errors],
    strawberry.union("ValidateExaminer"),
]
DeleteExaminerResult: Any = Annotated[
    Union[Examiner, *core_data.delete_examiner_errors],
    strawberry.union("DeleteExaminerResult"),
]
MergeExaminersResult: Any = Annotated[
    Union[Examiner, *core_data.merge_errors],
    strawberry.union("MergeExaminersResult"),
]
CreateDocumentResult: Any = Annotated[
    Union[WrittenExam, OralExam, *core_data.create_document_errors],
    strawberry.union(
        "CreateDocumentResult",
        description="Note that it is possible here to use `... on Document`.",
    ),
]
UpdateDocumentDataResult: Any = Annotated[
    Union[WrittenExam, OralExam, *core_data.update_document_data_errors],
    strawberry.union(
        "UpdateDocumentDataResult",
        description="Note that it is possible here to use `... on Document`.",
    ),
]
UpdateDocumentFileResult: Any = Annotated[
    Union[WrittenExam, OralExam, *core_data.update_document_file_errors],
    strawberry.union(
        "UpdateDocumentFileResult",
        description="Note that it is possible here to use `... on Document`.",
    )
]
DeleteDocumentResult: Any = Annotated[
    Union[WrittenExam, OralExam, *core_data.delete_document_errors],
    strawberry.union(
        "DeleteDocumentResult",
        description="Note that it is possible here to use `... on Document`.",
    ),
]
CreateExamRequestResult: Any = Annotated[
    Union[ExamRequest, *exam_requests.create_request_errors],
    strawberry.union("CreateExamRequestResult"),
]
AssignUserToExamRequestResult: Any = Annotated[
    Union[ExamRequest, *exam_requests.assign_user_errors],
    strawberry.union("AssignUserToExamRequestResult"),
]
DeleteExamRequestResult: Any = Annotated[
    Union[ExamRequest, *exam_requests.delete_request_errors],
    strawberry.union("DeleteExamRequestResult"),
]
ArchiveExamRequestResult: Any = Annotated[
    Union[ExamRequest, *exam_requests.archive_exam_request_errors],
    strawberry.union("ArchiveExamRequestResult"),
]
UploadResult: Any = Annotated[
    Union[DocumentUpload, *uploads.upload_errors],
    strawberry.union("UploadResult"),
]
UploadWithTagResult: Any = Annotated[
    Union[DocumentUpload, *uploads.upload_with_tag_errors],
    strawberry.union("UploadWithTagResult"),
]
UpdateUploadDepositResult: Any = Annotated[
    Union[DocumentUpload, *uploads.update_deposit_errors],
    strawberry.union("UpdateUploadDepositResult"),
]
UpdateUploadTagResult: Any = Annotated[
    Union[DocumentUpload, *uploads.update_tag_errors],
    strawberry.union("UpdateUploadTagResult"),
]
UpdateUploadStateResult: Any = Annotated[
    Union[DocumentUpload, *uploads.update_state_errors],
    strawberry.union("UpdateUploadStateResult"),
]
AssignUserToUploadResult: Any = Annotated[
    Union[DocumentUpload, *uploads.assign_user_errors],
    strawberry.union("AssignUserToUploadResult"),
]
DeleteUploadResult: Any = Annotated[
    Union[DocumentUpload, *uploads.delete_errors],
    strawberry.union("DeleteUploadResult"),
]
CreatePreviewResult: Any = Annotated[
    Union[Preview, *uploads.create_preview_errors],
    strawberry.union("CreatePreviewResult"),
]
CreateOrderResult: Any = Annotated[
    Union[Order, *orders.create_order_errors],
    strawberry.union("CreateOrderResult"),
]
UpdateOrderResult: Any = Annotated[
    Union[Order, *orders.update_order_errors],
    strawberry.union("UpdateOrderResult"),
]
DeleteOrderResult: Any = Annotated[
    Union[Order, *orders.delete_order_errors],
    strawberry.union("DeleteOrderResult"),
]
DeleteOwnOrderResult: Any = Annotated[
    Union[Order, *orders.delete_own_order_errors],
    strawberry.union("DeleteOwnOrderResult"),
]
UpdateUserDataResult: Any = Annotated[
    Union[User | User, *login.update_user_data_errors],
    strawberry.union("UpdateUserDataResult"),
]
LoginResult: Any = Annotated[
    Union[Credentials, *login.login_errors],
    strawberry.union("LoginResult"),
]
TransactionResult: Any = Annotated[
    Union[Transaction, *transactions.transaction_errors],
    strawberry.union("TransactionResult"),
]
UndoTransactionResult: Any = Annotated[
    Union[Transaction, *transactions.undo_transaction_errors],
    strawberry.union("UndoTransactionResult"),
]
CreateDepositResult: Any = Annotated[
    Union[Transaction, *transactions.create_deposit_errors],
    strawberry.union("CreateDepositResult"),
]
UpdateDepositResult: Any = Annotated[
    Union[Deposit, *transactions.update_deposit_errors],
    strawberry.union("UpdateDepositResult"),
]
ReturnDepositResult: Any = Annotated[
    Union[Transaction, *transactions.return_deposit_errors],
    strawberry.union("ReturnDepositResult"),
]
PayoutRewardResult: Any = Annotated[
    Union[Transaction, *transactions.payout_reward_errors],
    strawberry.union("PayoutRewardResult"),
]
PrintResult: Any = Annotated[
    Union[TransactionList, *transactions.print_errors],
    strawberry.union("PrintResult"),
]
PrintJobResult: Any = Annotated[
    Union[PrintJob, *transactions.print_errors],
    strawberry.union("PrintJobResult"),
]
CancelPrintJobResult: Any = Annotated[
    Union[None, *transactions.cancel_print_errors],
    strawberry.union("CancelPrintJobResult"),
]
FinalizePrintJobResult: Any = Annotated[
    Union[TransactionList, *transactions.finalize_print_errors],
    strawberry.union("FinalizePrintJobResult"),
]
MarkPrintJobFinishedResult: Any = Annotated[
    Union[None, *transactions.mark_print_finished_errors],
    strawberry.union("MarkPrintJobFinishedResult"),
]
FinalizePrintJobTransactions: Any = Annotated[
    Union[FinalizePrintJobTransactions, *transactions.finalize_prepared_undo_transaction_errors],
    strawberry.union("FinalizePrintJobTransactions"),
]
PreparePrintResult: Any = Annotated[
    Union[DocumentIdList, *transactions.prepare_print_errors],
    strawberry.union("PreparePrintResult"),
]
CreateBillingPointResult: Any = Annotated[
    Union[BillingPoint, *finance.create_billing_point_errors],
    strawberry.union("CreateBillingPointResult"),
]
DeleteBillingPointResult: Any = Annotated[
    Union[BillingPoint, *finance.delete_billing_point_errors],
    strawberry.union("DeleteBillingPointResult"),
]
CreateInformationBannerResult: Any = Annotated[
    Union[InformationBanner, *information_banner.create_information_banner_errors],
    strawberry.union("CreateInformationBannerResult"),
]
UpdateInformationBannerResult: Any = Annotated[
    Union[InformationBanner, *information_banner.update_information_banner_errors],
    strawberry.union("UpdateInformationBannerResult"),
]
DeleteInformationBannerResult: Any = Annotated[
    Union[InformationBanner, *information_banner.delete_information_banner_errors],
    strawberry.union("DeleteInformationBannerResult"),
]

@gql_type
class Mutation:
    @gql_mutation(perm=Permission.CREATE_UNVALIDATED_DATA,
                  impl=core_data.create_lecture)
    def create_unvalidated_lecture(
        self, name: str, faculty_id: FacultyId
    ) -> LectureResult:
        """
        Creates a new lecture that is not yet validated. A valid faculty id
        must be provided. The name may not be empty and must be different
        to already existing lectures.

        Returns the created lecture or an according error.

        Note: This endpoint is more restricted, but can be used with less
        permissions than "createLecture".
        """
        return core_data.create_lecture(
            LectureInput(name, faculty_id), validated=False
        )

    @gql_mutation(perm=Permission.CREATE_DATA,
                  impl=core_data.create_lecture)
    def create_lecture(
        self, data: LectureInput, validated: bool = True
    ) -> LectureResult:
        """
        Creates a new lecture. A valid faculty id must be provided. The name
        may not be empty and must be different to already existing lectures.

        Returns the created lecture or an according error.
        """
        return core_data.create_lecture(data, validated)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.update_lecture)
    def update_lecture(
        self, lecture_id: LectureId, data: LectureUpdateInput
    ) -> LectureResult:
        """
        Updates the data of the specified, already existing, lecture. The
        data is subject to the same restrictions as if creating a new lecture.

        Returns the updated lecture or an according error.
        """
        return core_data.update_lecture(lecture_id, data)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.update_lecture_aliases)
    def update_lecture_aliases(
        self,
        lecture_id: LectureId,
        aliases: List[str],
        remove_existing: bool = False,
    ) -> LectureResult:
        """
        Updates the aliases of the specified, already existing, lecture. Per
        default, the new aliases are added to the existing aliases.
        Alternatively, the existing aliases can be removed. Aliases must
        be different from each other and from already existing lectures.

        Returns the updated lecture or an according error.
        """
        return core_data.update_lecture_aliases(
            lecture_id, aliases, remove_existing
        )

    @gql_mutation(perm=Permission.VALIDATE_DATA,
                  impl=core_data.validate_lecture)
    def validate_lecture(self, lecture_id: LectureId) -> ValidateLecture:
        """
        Validates the specified, already existing, lecture. This is a no-op
        if the lecture is already validated.

        Returns the lecture or an error if the lecture does not exist.

        Note: Validation can not be undone.
        """
        return core_data.validate_lecture(lecture_id)

    @gql_mutation(perm=Permission.DELETE_DATA,
                  impl=core_data.delete_lecture)
    async def delete_lecture(
        self, info: Info[GQLContext, Any], lecture_id: LectureId
    ) -> DeleteLectureResult:
        """
        Deletes the existing lecture with the specified id (including aliases).
        If any document references this lecture, the lecture is not deleted
        and an error is returned.

        Returns the deleted lecture or an according error.
        """
        return await core_data.delete_lecture(info, lecture_id)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.merge_lectures)
    def merge_lectures(
        self,
        primary_lecture_id: LectureId,
        secondary_lecture_id: LectureId,
        force: bool = False,
    ) -> MergeLecturesResult:
        """
        Merges two existing lectures with the specified ids (including
        aliases). This deletes the secondary lecture and adds all related
        aliases, documents and deposits to the primary lecture.

        Returns REVERSED_MERGE_PREFERABLE if merging in reverse direction
        seems clearly preferable, as only the primary lecture is validated.
        The `force` option  can be used to ignore this.

        Returns the merged lecture or an according error.
        """
        return core_data.merge_lectures(
            primary_lecture_id, secondary_lecture_id, force
        )

    @gql_mutation(perm=Permission.CREATE_UNVALIDATED_DATA,
                  impl=core_data.create_examiner)
    def create_unvalidated_examiner(
        self,
        name: str,
        prename: Optional[str] = None,
        institute: Optional[str] = None,
    ) -> CreateExaminerResult:
        """
        Creates a new examiner that is not yet validated. The name may not
        be empty and the combination of prename, name and institute must be
        unique.

        Returns the created examiner or an according error.

        Note: This endpoint is more restricted, but can be used with less
        permissions than "createExaminer".
        """
        return core_data.create_examiner(
            ExaminerInput(name, prename, institute), validated=False
        )

    @gql_mutation(perm=Permission.CREATE_DATA,
                  impl=core_data.create_examiner)
    def create_examiner(
        self, data: ExaminerInput, validated: bool = True
    ) -> CreateExaminerResult:
        """
        Creates a new examiner. The name may not be empty and the combination
        of prename, name and institute must be unique.

        Returns the created examiner or an according error.
        """
        return core_data.create_examiner(data, validated)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.update_examiner)
    def update_examiner(
        self, examiner_id: ExaminerId, data: ExaminerUpdateInput
    ) -> UpdateExaminerResult:
        """
        Updates the data of the specified, already existing, examiner. The
        data is subject to the same restrictions as if creating a new
        examiner.

        Returns the updated examiner or an according error.
        """
        return core_data.update_examiner(examiner_id, data)

    @gql_mutation(perm=Permission.VALIDATE_DATA,
                  impl=core_data.validate_examiner)
    def validate_examiner(self, examiner_id: ExaminerId) -> ValidateExaminer:
        """
        Validates the specified, already existing, examiner. This is a no-op
        if the examiner is already validated.

        Returns the examiner or an error if the examiner does not exist.

        Note: Validation can not be undone.
        """
        return core_data.validate_examiner(examiner_id)

    @gql_mutation(perm=Permission.DELETE_DATA,
                  impl=core_data.delete_examiner)
    async def delete_examiner(
        self, info: Info[GQLContext, Any], examiner_id: ExaminerId
    ) -> DeleteExaminerResult:
        """
        Deletes the existing examiner with the specified id. If any document
        references this examiner, the examiner is not deleted and an error is
        returned.

        Returns the deleted examiner or an according error.
        """
        return await core_data.delete_examiner(info, examiner_id)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.merge_examiners)
    def merge_examiners(
        self,
        primary_examiner_id: ExaminerId,
        secondary_examiner_id: ExaminerId,
        force: bool = False,
    ) -> MergeExaminersResult:
        """
        Merges two existing examiners with the specified ids. This deletes the
        secondary examiner and adds all related documents to the primary
        examiner.

        Returns REVERSED_MERGE_PREFERABLE if merging in reverse direction
        seems clearly preferable (if only the primary examiner is validated,
        or if the primary examiner has additional data such as a prename).
        The `force` option  can be used to ignore this.

        Returns the merged examiner or an according error.
        """
        return core_data.merge_examiners(
            primary_examiner_id, secondary_examiner_id, force
        )

    @gql_mutation(perm=Permission.CREATE_DATA,
                  impl=core_data.create_document)
    def create_document(
        self, data: DocumentInput, file: Optional[Upload]
    ) -> CreateDocumentResult:
        """
        Creates a new document with the provided data and file (or no file).
        In the data, at least one lecture and at least one examiner must be
        provided. For public documents, the lectures and examiners must be
        validated and a file must be present. The file must be a valid PDF.
        Metadata must be provided as specified for the document type.

        Returns the created document or an according error.
        """
        return core_data.create_document(data, file)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.update_document_data)
    def update_document_data(
        self, document_id: DocumentId, data: DocumentUpdateInput
    ) -> UpdateDocumentDataResult:
        """
        Updates the data of the specified, already existing, document.
        The data is subject to the same restrictions as if creating a new
        document.

        Note: If the endpoint is used to change the document type, this will
        fail if the type specific data does not match. E.g., if the new type
        is WRITTEN_EXAM, it is necessary to provide writtenExamData with a
        solution type.

        Returns the updated document or an according error.
        """
        return core_data.update_document_data(document_id, data)

    @gql_mutation(perm=Permission.UPDATE_DATA,
                  impl=core_data.update_document_file)
    def update_document_file(
        self, document_id: DocumentId, file: Optional[Upload]
    ) -> UpdateDocumentFileResult:
        """
        Updates or deletes (if the parameter is null) the file of the
        specified, already existing, document. Files of public documents can
        not be deleted.

        Returns the updated document or an according error.
        """
        return core_data.update_document_file(document_id, file)

    @gql_mutation(perm=Permission.DELETE_DATA,
                  impl=core_data.delete_document)
    async def delete_document(
        self,
        info: Info[GQLContext, Any],
        document_id: DocumentId,
        delete_from_orders: bool = False,
    ) -> DeleteDocumentResult:
        """
        Deletes the existing document with the specified id. If the document
        is contained in one or multiple orders and `deleteFromOrders` is false,
        the document is not deleted and an error is returned.

        If `deleteFromOrders` is true, the document is deleted and removed from
        all orders. Orders that contain no other document are deleted.

        Returns the deleted document or an according error.
        """
        return await core_data.delete_document(
            info, document_id, delete_from_orders
        )

    @gql_mutation(perm=Permission.CREATE_EXAM_REQUESTS,
                  impl=exam_requests.create_exam_request)
    def create_exam_request(
        self, state: RequestState, data: DocumentInput, file: Optional[Upload]
    ) -> CreateExamRequestResult:
        """
        Creates a new exam request with the provided data and file (or no
        file). In the data, at least one lecture and at least one examiner must
        be provided. For public documents, the lectures and examiners must be
        validated and a file must be present. The file must be a valid PDF.
        Further, the server might restrict which document types are allowed for
        exam requests (see config.documents).

        Returns the created exam request or an according error.
        """
        return exam_requests.create_exam_request(state, data, file)

    @gql_mutation(perm=Permission.UPDATE_EXAM_REQUESTS,
                  impl=exam_requests.update_exam_request_state)
    def update_exam_request_state(
        self, request_id: RequestId, state: RequestState
    ) -> CreateExamRequestResult:
        """
        Updates the state of the specified, already existing, exam request.

        Returns the updated exam request or an according error.
        """
        return exam_requests.update_exam_request_state(request_id, state)

    @gql_mutation(perm=Permission.ASSIGN_USERS,
                  impl=exam_requests.assign_user_to_exam_request)
    def assign_user_to_exam_request(
        self, request_id: RequestId, identifier: Optional[str]
    ) -> AssignUserToExamRequestResult:
        """
        Assigns the specified user to the exam request or unassigns the current
        user (if `identifier` is null). Note that the identifier must match a
        registered user or an error is raised.

        Returns the updated exam request or an according error.
        """
        return exam_requests.assign_user_to_exam_request(request_id, identifier)

    @gql_mutation(perm=Permission.DELETE_EXAM_REQUESTS,
                  impl=exam_requests.delete_exam_request)
    def delete_exam_request(
        self, request_id: RequestId,
    ) -> DeleteExamRequestResult:
        """
        Deletes the specified exam request. Note that this also deletes any
        documents associated with this request will also be deleted.

        Returns the deleted exam request or an according error.
        """
        return exam_requests.delete_exam_request(request_id)

    @gql_mutation(perm=Permission.UPDATE_EXAM_REQUESTS,
                  impl=exam_requests.archive_exam_request)
    def archive_exam_request(
        self, request_id: RequestId, archived: bool
    ) -> ArchiveExamRequestResult:
        """
        Updates the archived status of the specified exam requests.

        Returns the archived exam request or an according error.
        """
        return exam_requests.archive_exam_request(request_id, archived)

    @gql_mutation(perm=Permission.CREATE_UPLOADS,
                  impl=uploads.create_upload_for_tag)
    def create_upload_for_tag(
        self, tag: Optional[str], data: RestrictedDocumentInput, file: Upload, user_id: Optional[UserId] = None
    ) -> UploadWithTagResult:
        """
        Creates a new document upload that uses the specified tag for
        assigning the upload to a deposit. If no tag is provided, an anonymous
        upload is created. The document is initialized with the provided data
        and file. In the data, at least one lecture and at least one examiner
        must be provided. The file must be a valid PDF. Further, the server
        might restrict which document types are allowed for uploads (see
        config.documents).
        Metadata must be provided as specified for the document type.

        Returns the created upload or an according error.

        This endpoint only allows to specify a restricted subset of the
        available attributes of a document, while the remainder is set by
        the server as fitting for a newly created upload.
        """
        print("123")
        return uploads.create_upload_for_tag(tag, data, file, user_id)

    @gql_mutation(perm=Permission.CREATE_UPLOADS,
                  impl=uploads.create_upload_for_deposit)
    def create_upload_for_deposit(
        self,
        deposit_id: DepositId,
        data: RestrictedDocumentInput,
        file: Upload,
        user_id: Optional[UserId] = None,
    ) -> UploadResult:
        """
        Creates a new document upload that is assigned to the specified
        deposit. The document is initialized with the provided data and file.
        In the data, at least one lecture and at least one examiner must be
        provided. The file must be a valid PDF. Further, the server might
        restrict which document types are allowed for uploads (see
        config.documents).
        Metadata must be provided as specified for the document type.

        Returns the created upload or an according error.

        This endpoint only allows to specify a restricted subset of the
        available attributes of a document, while the remainder is set by
        the server as fitting for a newly created upload.
        """
        return uploads.create_upload_for_deposit(deposit_id, data, file, user_id)

    @gql_mutation(perm=Permission.UPDATE_UPLOADS,
                  impl=uploads.update_upload_data)
    def update_upload_data(
        self,
        upload_id: UploadId,
        data: Optional[RestrictedDocumentUpdateInput] = None,
        file: Optional[Upload] = None,
    ) -> UploadResult:
        """
        Updates the data and/or file of the specified, already existing,
        upload. Both data and file may be null (and are not changed in this
        case). Accordingly, clients should not upload a file if they only want
        to change the data of the upload. Both the data and the file are
        subject to same restrictions as if creating a new upload.

        This will always reset the state of the upload to PENDING. Further, the
        update is rejected if the associated document is already published.

        Note: The endpoint is intended for users to update uploads created by
        themselves. For general purpose document editing, "updateDocumentData"
        should be used instead.

        Returns the updated upload or an according error.
        """
        return uploads.update_upload_data(upload_id, data, file)

    @gql_mutation(perm=Permission.VALIDATE_UPLOADS,
                  impl=uploads.update_upload_state)
    def update_upload_state(
        self,
        upload_id: UploadId,
        upload_input: UploadStateInput,
        public: Optional[bool] = None,
    ) -> UpdateUploadStateResult:
        """
        Updates data related to the state of the specified, already existing,
        upload. Additionally, the endpoint allows to publish or unpublish the
        associated document.

        Returns the updated upload or an according error.
        """
        return uploads.update_upload_state(upload_id, upload_input, public)

    @gql_mutation(perm=Permission.UPDATE_UPLOADS,
                  impl=uploads.update_upload_tag)
    def update_upload_tag(
        self, upload_id: UploadId, tag: Optional[str]
    ) -> UpdateUploadTagResult:
        """
        Reassigns the specified, already existing, upload by providing a new
        tag. If the tag is null, the upload is set to anonymous.

        Returns the updated upload or an according error.
        """
        return uploads.update_upload_tag(upload_id, tag)

    @gql_mutation(perm=Permission.UPDATE_UPLOADS,
                  impl=uploads.update_upload_deposit)
    def update_upload_deposit(
        self, upload_id: UploadId, deposit_id: DepositId
    ) -> UpdateUploadDepositResult:
        """
        Reassigns the specified, already existing, upload by providing a new
        associated deposit. Note that this is intended to be used only by the
        creator of the upload, such that the associated deposit can (mostly)
        be guaranteed to be correct.

        Returns the updated upload or an according error.
        """
        return uploads.update_upload_deposit(upload_id, deposit_id)

    @gql_mutation(perm=Permission.ASSIGN_USERS,
                  impl=uploads.assign_user_to_upload)
    def assign_user_to_upload(
        self, upload_id: UploadId, identifier: Optional[str]
    ) -> AssignUserToUploadResult:
        """
        Assigns the specified user to the upload or unassigns the current user
        (if `identifier` is null). Note that the identifier must match a registered
        user or an error is raised.

        Returns the updated upload or an according error.
        """
        return uploads.assign_user_to_upload(upload_id, identifier)

    @gql_mutation(perm=Permission.DELETE_UPLOADS,
                  impl=uploads.delete_upload)
    async def delete_upload(
        self, info: Info[GQLContext, Any], upload_id: UploadId,
    ) -> DeleteUploadResult:
        """
        Deletes the existing upload with the specified id. If the upload
        is contained in one or multiple orders it is not deleted and an error
        is returned. Also, the upload is not deleted if the associated document
        is already published.

        Note: The endpoint is intended for users to delete uploads created by
        themselves. For other cases, "deleteDocument" should be used instead.

        Returns the deleted upload or an according error.
        """
        return await uploads.delete_upload(info, upload_id)

    @gql_mutation(perm=Permission.CREATE_UPLOADS,
                  impl=uploads.create_preview)
    def create_preview(
        self, data: RestrictedDocumentInput, file: Upload
    ) -> CreatePreviewResult:
        """
        Generates a preview PDf as if a new document was created with the
        specified input data and file. This is intended so that clients can
        provide a preview in cases where part of the PDF is generated by the
        server (from the metadata). In case of invalid data, the same errors
        as for a new document are returned.

        Returns the preview or an according error.
        """
        return uploads.create_preview(data, file)

    @gql_mutation(perm=Permission.CREATE_ORDERS,
                  impl=orders.create_order)
    def create_order(
        self, tag: Optional[str], document_ids: List[DocumentId], user_id: Optional[UserId] = None
    ) -> CreateOrderResult:
        """
        Creates a new order with the specified tag containing the documents
        with the provided ids. The order must not be empty, i.e. at least one
        document must be provided.

        Returns the created order or an according error.
        """
        return orders.create_order(tag, document_ids, user_id)

    @gql_mutation(perm=Permission.UPDATE_ORDERS,
                  impl=orders.update_order_documents)
    def update_order_documents(
        self, order_id: OrderId, document_ids: List[DocumentId]
    ) -> UpdateOrderResult:
        """
        Updates the documents of the specified, already existing, order. The
        current documents are replaced with the provided list, which must
        contain at least one document id.

        Returns the updated order or an according error.
        """
        return orders.update_order_documents(order_id, document_ids)

    @gql_mutation(perm=Permission.DELETE_ORDERS,
                  impl=orders.delete_order)
    async def delete_order(
        self, info: Info[GQLContext, Any], order_id: OrderId,
    ) -> DeleteOrderResult:
        """
        Deletes the existing order with the specified id.

        Returns the deleted order or an according error.
        """
        return await orders.delete_order(info, order_id)

    @gql_mutation(impl=login.update_user_specific_data)
    def update_user_specific_data(
        self, info: Info[GQLContext, Any],
        new_data: List[KeyValueInput],
        delete_old_data: bool = False,
    ) -> UpdateUserDataResult:
        """
        Allows clients to store arbitrary user specific data as a key-value
        map. The stored data is accessible only by the user that is currently
        authenticated (thus the endpoint requires authentication, but no
        specific permission). The endpoint enforces a limit on the total size
        of the data that is stored for one user, returning an error if the
        limit is exceeded.

        Already existing keys with the same name are overwritten by this. If
        `delete_old_data` is set to true, all previous data is deleted.

        Returns the currently authenticated user or an according error.
        """
        try:
            return login.update_user_specific_data(info, new_data, delete_old_data)
        except Exception as e:
            print(e)
            return e

    @gql_mutation(impl=login.login)
    def login(self, username: str, password: str, provider: AuthProviderId) -> LoginResult:
        """
        Tries to authenticate the user by using the configured authentication
        provider. If successful, a JSON Web Token (JWT) containing username,
        display name and permissions is generated.

        Returns the credentials (JWT and user info) or an according error.
        """
        return login.login(username, password, provider)

    @gql_mutation(perm=Permission.UNDO_TRANSACTIONS,
                  impl=transactions.undo_transaction)
    def undo_transaction(
        self, 
        info: Info[GQLContext, Any], 
        transaction_id: TransactionId, 
        payment_method_id: Optional[PaymentMethodId] = None,
        force: bool = False
    ) -> UndoTransactionResult:
        """
        Undo the transaction with the specified id and an optionally provided payment method.
        If the payment method is not specified, the payment method of the transaction to be undone is used.

        This has two effects:
        First, a new transaction with the inversed monetary value is created,
        such that the balance of the cashbox is restored.
        Second, any state changes related to the transaction are undone (e.g.
        a deposit that was returned by the transaction is restored).

        The new transaction is also undoable using this endpoint (and so on).
        However, each transaction can be undone only once. It is possible that
        undoing fails because the data to restore the previous state is no
        longer available (e.g. the associated upload was deleted).

        If there is a failed print job associated with the transaction to be undone and the current user,
        of which the invoice is still available for the api and if `force` is not true, then this
        mutation will return an error as most likely the whole invoice should be reverted (as the print process failed).
        Setting `force` to true will override this behavior and will prevent a revert of the associated invoice if applicable.

        Returns the new transaction or an according error.
        """
        a = transactions.undo_transaction(info.context, transaction_id, force_undo=force, payment_method_id=payment_method_id)
        print("sfd", a)
        return a

    @gql_mutation(perm=Permission.RECORD_TRANSACTIONS,
                  impl=transactions.record_donation)
    def record_donation(
        self,
        info: Info[GQLContext, Any],
        amount: Money,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        user_id: Optional[UserId] = None
    ) -> TransactionResult:
        """
        Records a donation. Both positive amount (revenue) and negative amount
        (expenditure) are supported.

        Returns the new transaction or an according error.
        """
        return transactions.record_donation(
            info.context, amount, accounting_position_id, payment_method_id, user_id
        )

    @gql_mutation(perm=Permission.RECORD_TRANSACTIONS,
                  impl=transactions.record_accounting_correction)
    def record_accounting_correction(
        self,
        info: Info[GQLContext, Any],
        amount: Money,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        comment: Optional[str] = None,
    ) -> TransactionResult:
        """
        Records an accounting correction, i.e. a correction of a previous
        incorrect transaction. Accounting corrections only relate to printing
        (not deposits or exams). Note that it should generally be preferred to
        undo a transaction; accounting corrections should only be used if this
        is not possible.

        Returns the new transaction or an according error.
        """
        return transactions.record_accounting_correction(
            info.context, amount, accounting_position_id, payment_method_id, comment
        )

    @gql_mutation(perm=Permission.CREATE_DEPOSITS,
                  impl=transactions.create_deposit)
    def create_deposit(
        self,
        info: Info[GQLContext, Any],
        data: DepositInput,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        user_id: Optional[UserId] = None,
    ) -> CreateDepositResult:
        """
        Creates a new deposit. At least one associated lecture must be
        provided. Optionally, the associated order and a comment can be
        specified. Also, an according monetary transaction is recorded.

        Note that this endpoint is not intended to be used in regular
        operation. The intention is to allow creating a deposit that was
        missing from the original print request.

        Returns the new transaction or an according error.
        """
        return transactions.create_deposit(
            info.context, data, accounting_position_id, payment_method_id, user_id
        )

    @gql_mutation(perm=Permission.UPDATE_DEPOSITS,
                  impl=transactions.update_deposit)
    def update_deposit(
        self, deposit_id: DepositId, data: DepositUpdateInput
    ) -> UpdateDepositResult:
        """
        Updates the data of the specified, already existing, deposit. The
        data is subject to the same restrictions as if creating a new deposit.

        The lectures of the deposit are not preserved but fully replaced.

        Returns the updated deposit or an according error.
        """
        return transactions.update_deposit(deposit_id, data)

    @gql_mutation(perm=Permission.RETURN_DEPOSITS,
                  impl=transactions.return_deposit)
    def return_deposit(
        self,
        info: Info[GQLContext, Any],
        deposit_id: DepositId,
        upload_id: Optional[UploadId],
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        user_id: Optional[UserId] = None,
        force: bool = False,
    ) -> ReturnDepositResult:
        """
        Payout of a deposit. That includes deleting the deposit as well as
        recording an appropriate transaction for the specified accounting
        position. If an upload is specified, it is updated to indicate that
        the deposit was returned.

        This endpoint performs a number of sanity checks and returns an error
        if any check fails:
         - If a deposit is directly referenced by an upload, it can only be
           returned in combination with the referencing upload and vice versa.
         - For each upload, a deposit can be returned only once.
         - Per default, an upload must be specified and the state of the
           upload may not be REJECTED.

        The last check can be ignored by setting "force" to true. However,
        in order to avoid errors clients should only use this option after
        displaying an explicit warning to the user.

        Returns the created transaction or an according error.
        """
        return transactions.return_deposit(
            info.context,
            deposit_id,
            upload_id,
            accounting_position_id,
            payment_method_id,
            force,
            user_id
        )

    @gql_mutation(perm=Permission.PAYOUT_REWARDS,
                  impl=transactions.payout_reward)
    def payout_reward(
        self,
        info: Info[GQLContext, Any],
        upload_id: UploadId,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        user_id: Optional[UserId] = None,
        force: bool = False,
    ) -> ReturnDepositResult:
        """
        Payout of a reward. A reward is always tied to an upload and available
        only once for each upload (and only if permitted by the reward policy
        of the server). Also creates an according transaction.

        If the state of the upload is REJECTED, the server will per default
        return an error. This can be ignored by setting "force" to true.
        Note that clients should only use this option after displaying an
        explicit warning to the user.

        Returns the created transaction or an according error.
        """
        return transactions.payout_reward(
            info.context,
            upload_id,
            accounting_position_id,
            payment_method_id,
            force,
            user_id
        )

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS,
                  impl=transactions.print_documents)
    async def print_documents(
        self,
        info: Info[GQLContext, Any],
        document_ids: List[DocumentId],
        deposits: List[List[LectureId]],
        tag: str,
        total_price: Money,
        printer_id: PrinterId,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        user_id: Optional[UserId] = None,
        donation: Money = Money(Decimal(0)),
        returned_deposits: List[ReturnDepositInput] = [],
        rewards: List[UploadId] = [],
        print_frontpage: bool = True,
        force_deposits_and_rewards: bool = False,
    ) -> PrintResult:
        """
        Prints the given list of documents. In addition, the endpoint allows to
        specify deposits that are created (via the lectures of each deposit),
        deposits that are returned, rewards that are paid, and a (positive)
        donation. To ensure that the price displayed by the client is correct,
        the total price must be specified (i.e., printing + deposits + donation
        - returned deposits - rewards) and an error is returned if the price is
        incorrect. Clients can either calculate the price themselves with the
        values in config.price or use the "price" endpoint. Note that even when
        using the "price" endpoint, returned deposits and rewards need to be
        subtracted manually.

        Depending on the configuration, the server per default prints a
        frontpage before the documents are printed. The client can explicitly
        request that no frontpage is printed using the according flag.

        The tag is used for the created deposits and possibly printed on the
        frontpage. Further, a valid combination of a printer and an accounting
        position must be specified (see config.printers).

        Note that it is not possible to print a document multiple times. At
        least one document must be provided and a file must be available for
        each of the documents.

        One transaction is created for the printing, one for each of the
        deposits/rewards and one for the donation (if not zero). Returns a
        list of the created transactions or an according error.
        """
        return await transactions.print_documents(
            info.context,
            document_ids,
            deposits,
            tag,
            total_price,
            printer_id,
            accounting_position_id,
            payment_method_id,
            donation,
            returned_deposits,
            rewards,
            print_frontpage,
            force_deposits_and_rewards,
            user_id
        )

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS,
                  impl=transactions.print_documents)
    async def submit_print_documents_job(
        self,
        info: Info[GQLContext, Any],
        document_ids: List[DocumentId],
        deposits: List[List[LectureId]],
        tag: str,
        total_price: Money,
        printer_id: PrinterId,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        user_id: Optional[UserId] = None,
        donation: Money = Money(Decimal(0)),
        returned_deposits: List[ReturnDepositInput] = [],
        rewards: List[UploadId] = [],
        print_frontpage: bool = True,
        force_deposits_and_rewards: bool = False,
    ) -> PrintJobResult:
        """
        See the documentation of the (synchronous) print_documents mutation.
        """
        result = await transactions.print_documents(
            info.context,
            document_ids,
            deposits,
            tag,
            total_price,
            printer_id,
            accounting_position_id,
            payment_method_id,
            donation,
            returned_deposits,
            rewards,
            print_frontpage,
            force_deposits_and_rewards,
            job=True,
            user_id=user_id
        )
        if isinstance(result, UUID):
            with database.connect() as connection:
                return query_print_job_by_id(connection, result)
        return result

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS, impl=transactions.print_documents)
    def cancel_print_documents_job(
        self,
        info: Info[GQLContext, Any],
        print_job_id: PrintJobId
    ) -> CancelPrintJobResult:
        """
        Attempt to cancel a print job currently present.
        The return will indicate whether the job was successfully cancelled or not.
        
        Note: As in general with print jobs, the client is required to query the result of the print job successfully.
        Otherwise the user may be prohipited from creating another print job.
        """
        return transactions.cancel_print_job(info.context, print_job_id)

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS, impl=transactions.finalize_print_documents_job)
    def finalize_print_documents_job(
        self,
        info: Info[GQLContext, Any],
        print_job_id: PrintJobId
    ) -> FinalizePrintJobResult:
        """
        Retrieve the result of the print job.
        For every print job submitted, this endpoint must be called sometime in the future.
        
        Note: As in general with print jobs, the client is required to query the result of the print job successfully.
        Otherwise the user may be prohipited from creating another print job.
        """
        result = transactions.finalize_print_documents_job(info.context, print_job_id)
        if isinstance(result, List):
            return TransactionList(result)
        else:
            return result

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS,impl=transactions.mark_print_documents_job_as_finished)
    def mark_print_documents_job_as_finished(
        self,
        info: Info[GQLContext, Any],
        print_job_id: PrintJobId
    ) -> MarkPrintJobFinishedResult:
        """
        Marks the given print job as finished.
        The return will indicate whether the job was successfully marked as finished.
        This is intended to finish a print job only iff for some reason the server is incapable of getting the correct state by itself.
        
        Note: As in general with print jobs, the client is required to query the result of the print job successfully.
        Otherwise the user may be prohipited from creating another print job.
        """
        return transactions.mark_print_documents_job_as_finished(info.context, print_job_id)

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS, impl=transactions.finalize_prepared_undo_transactions)
    def finalize_prepared_undo_transactions(
        info: Info[GQLContext, Any],
        transaction_ids: List[PreparedUndoTransactionId],
        payment_method_id: Optional[PaymentMethodId] = None,
        print_job_id: Optional[PrintJobId] = None
    ) -> FinalizePreparedUndoTransactionResult:
        """
        Attempts to finalize prepared undo transactions, that is actually undo the transactions.
        If a print_job_id is supplied, there is also an attempt to revert the actual invoice created during prior printing.
        This may however fail. In this case (or if no print job was specified), a new invoice will be created to correct the transactions.
        """
        result = transactions.finalize_prepared_undo_transactions(
            info.context,
            transaction_ids,
            payment_method_id,
            print_job_id
        )
        return result

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS, impl=transactions.finalize_prepared_undo_transactions)
    def revert_print_job(
        info: Info[GQLContext, Any],
        print_job_id: PrintJobId,
        payment_method_id: Optional[PaymentMethodId] = None,
    ) -> FinalizePreparedUndoTransactionResult:
        """
        Attempts to revert a previously made print_job.
        This may however fail. In this case, a new invoice will be created to correct the transactions.
        """
        result = transactions.revert_print_job(
            info.context,
            print_job_id,
            payment_method_id,
        )
        return result

    @gql_mutation(perm=Permission.PRINT_DOCUMENTS,
                  impl=transactions.prepare_documents_for_printing)
    def prepare_documents_for_printing(
        self,
        document_ids: List[DocumentId],
    ) -> PreparePrintResult:
        """
        Prepares each given document for printing.
        This aims to speed up printing after the documents have been sent to the print mutation.
        """
        result = transactions.prepare_documents_for_printing(
            document_ids
        )
        return DocumentIdList(result)

    @gql_mutation(perm=Permission.MODIFY_FINANCE_DATA,
                  impl=finance.create_billing_point)
    def create_billing_point(
        self,
        accounting_position_id: AccountingPositionId,
        timestamp: Optional[datetime.datetime] = None,
    ) -> CreateBillingPointResult:
        """
        Creates a new billing point for the specified accounting position.
        Optionally, a timestamp can be specified instead of using the current
        time (this should not be necessary in most cases).

        Returns the new billing point or an according error.
        """
        return finance.create_billing_point(
            accounting_position_id, timestamp
        )

    @gql_mutation(perm=Permission.MODIFY_FINANCE_DATA,
                  impl=finance.delete_billing_point)
    def delete_billing_point(
        self, billing_point_id: BillingPointId
    ) -> DeleteBillingPointResult:
        """
        Deletes the specified billing point.

        Note: It is allowed to delete a billing point which is not the newest
        of its accounting position. Its transactions are then contained in the
        next billing point.

        Returns the deleted billing point or an according error.
        """
        return finance.delete_billing_point(billing_point_id)

    @gql_mutation(perm=Permission.QUERY_FINANCE_DATA)
    def confiscate_deposits(
        self,
        info: Info[GQLContext, Any],
        commit: bool = False,
        threshold_days: Optional[int] = None
    ) -> DepositConfiscationResult:
        """
        Performs a deposit confiscation, i.e., deletes all deposits that are
        older than the given threshold (the value transfers into equity). If no
        threshold is specified, the configured default is used.

        As long as `commit` is set to false, nothing is deleted and only the
        result is calculated.

        Note that the endpoint requires `MODIFY_FINANCE_DATA` permissions to
        actually perform the deletion.

        Returns a summary of the confiscation.
        """
        return finance.confiscate_deposits(info, commit, threshold_days)
    
    @gql_mutation(perm=Permission.CREATE_INFORMATION_BANNERS)
    def create_information_banner(
        self,
        start_time: datetime.datetime,
        texts: List[InformationBannerTextInput],
        type: InformationBannerType,
        end_time: Optional[datetime.datetime] = None,
        visible_after: Optional[datetime.datetime] = None,
    ) -> CreateInformationBannerResult:
        """
        Creates an information banner starting and optionally ending at the specified timestamps with the provided text.

        Returns the newly created information banner or an accoding error.
        """
        return information_banner.create_information_banner(
            start_time=start_time, 
            end_time=end_time, 
            texts=texts,
            type=type,
            visible_after=visible_after
        )

    @gql_mutation(perm=Permission.UPDATE_INFORMATION_BANNERS)
    def update_information_banner(
        self,
        id: InformationBannerId,
        type: Optional[InformationBannerType] = None,
        texts: List[InformationBannerTextInput] = [],
        start_time: Optional[datetime.datetime] = None,
        end_time: Optional[datetime.datetime] = None,
        visible_after: Optional[datetime.datetime] = None,
    ) -> UpdateInformationBannerResult:
        """
        Updates an information banner by adjusting the start or end timestamps.
        The provided texts will replace any existing corresponding text and will leave other texts unchanged.

        Returns the updated information banner or an accoding error.
        """
        return information_banner.update_information_banner(
            id=id,
            start_time=start_time, 
            end_time=end_time, 
            texts=texts,
            type=type,
            visible_after=visible_after
        )
    
    @gql_mutation(perm=Permission.DELETE_INFORMATION_BANNERS)
    def delete_information_banner(
        self,
        info: Info[GQLContext, Any],
        id: InformationBannerId,
    ) -> DeleteInformationBannerResult:
        """
        Deletes the information banner corresponding to the provided id.

        Returns the deleted information banner or an accoding error.
        """
        return information_banner.delete_information_banner(info, id)
    
    @gql_mutation(perm=Permission.DELETE_OWN_ORDERS,
                  impl=orders.delete_own_order)
    async def delete_own_order(
        self, info: Info[GQLContext, Any], order_id: OrderId,
    ) -> DeleteOwnOrderResult:
        """
        Deletes the existing order with the specified id.

        Returns the deleted order or an according error.
        """
        return await orders.delete_own_order(info, order_id)