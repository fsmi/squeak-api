from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List

from sqlalchemy import (and_, func, not_, or_, select,  # type: ignore[import]
                        tuple_)
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.orm import aliased  # type: ignore[import]

from squeak_api.database import (document_lecture, documents, upload_lecture,
                                 uploads)
from squeak_api.document import DocumentType, RewardCategory
from squeak_api.scalars import LectureId, Money, UploadId
from squeak_api.utils.general import bool_from_str, str_to_enum_list

from . import UploadRewardPolicy


class FirstNUploads(UploadRewardPolicy):
    """
    This policy rewards for each lecture the first N uploaded documents,
    where N and the types of rewarded documents are configurable.
    Further, a grace period is used, i.e. uploads are still rewarded a few days
    after the number of rewarded documents is exceeded.
    """

    num_rewarded: int
    value: Money
    #: still give a reward a few days after num_rewarded is exceeded
    grace_period: timedelta
    #: only these types of documents can be rewarded
    applicable_types: List[DocumentType]
    #: whether only published documents are counted
    only_count_published: bool
    #: whether there are separate rewards per language
    reward_per_language: bool

    def __init__(self, config: Dict[str, str]):
        self.num_rewarded = int(config["num-rewarded-documents"])
        self.value = Money(Decimal(config["reward-value"]))
        grace_period_days = int(config["grace-period-days"])
        self.grace_period = timedelta(days=grace_period_days)
        self.applicable_types = str_to_enum_list(
            config["applicable-document-types"],
            DocumentType,
            error_msg="[rewards] applicable-types must have the format "
            '["WRITTEN_EXAM", "WRITTEN_MOCK", ...]',
        )
        self.only_count_published = bool_from_str(
            config["only-count-published"],
            "[rewards]",
            "only-count-published",
        )
        self.reward_per_language = bool_from_str(
            config["reward-per-language"],
            "[rewards]",
            "reward-per-language",
        )
        if self.num_rewarded < 1:
            raise ValueError(
                "[rewards] num-rewarded-documents must be at least 1"
            )

    def rewards_for_lectures(
        self, connection: Connection, lecture_ids: List[LectureId]
    ) -> List[List[RewardCategory]]:
        from squeak_api import cfg

        allowed_languages = cfg.documents.allowed_languages

        # We first use an inversed SQL query to get all lectures without
        # reward. Then, we calculate the complement in python.
        # The reason is that with this approach, we don't need to handle the
        # case of zero documents separately.
        applicable_types_db = [
            d_type.to_db_str() for d_type in self.applicable_types
        ]
        filters = [
            document_lecture.c.lecture_id.in_(lecture_ids),
            documents.c.document_type.in_(applicable_types_db),
        ]
        if self.only_count_published:
            filters.append(documents.c.published_on != None)  # noqa: E711

        # we want to group by lecture and document category
        columns = [document_lecture.c.lecture_id, documents.c.document_type]
        if self.reward_per_language:
            # languages is an array; unnest it so we get one row per language
            columns.append(func.unnest(documents.c.languages).label("languages"))

        # inner query selects all lecture/document type pairs where no reward
        # is applicable
        inner_stmt = (
            select(*columns)
            .select_from(
                documents.join(
                    document_lecture,
                    documents.c.document_id == document_lecture.c.document_id,
                )
            )
            .where(*filters)
            # group by lecture and category, than we can count the number of
            # already available documents for each combination
            .group_by(*columns)
            .having(func.count() >= self.num_rewarded)
        ).subquery()

        # now we can pack the result into arrays with the outer statement
        columns_agg = [
            inner_stmt.c.lecture_id,
            func.array_agg(inner_stmt.c.document_type)
        ]
        if self.reward_per_language:
            columns_agg.append(func.array_agg(inner_stmt.c.languages))
        stmt = (
            select(*columns_agg)
            .select_from(inner_stmt)
            .group_by(inner_stmt.c.lecture_id)
        )
        result = connection.execute(stmt)

        # full lists from which we can compute the complement
        if self.reward_per_language:
            all_categories = [
                RewardCategory(type, language)
                for type in self.applicable_types
                for language in allowed_languages
            ]
        else:
            all_categories = [
                RewardCategory(type, None)
                for type in self.applicable_types
            ]

        mapping = {}
        for row in result:
            if self.reward_per_language:
                assert len(row[1]) == len(row[2])
                pairs = list(zip(row[1], row[2]))
                complement = [
                    c for c in all_categories
                    if (c.type().to_db_str(), str(c.language)) not in pairs
                ]
            else:
                complement = [
                    c for c in all_categories
                    if c.type().to_db_str() not in row[1]
                ]
            mapping[row[0]] = complement
        return [mapping.get(id, all_categories) for id in lecture_ids]

    def reward_available(
        self, connection: Connection, upload_ids: List[UploadId]
    ) -> List[bool]:
        end_of_considered_timespan = datetime.now() - self.grace_period
        # Similar to `rewards_for_lectures`, we first calculate the the
        # upload/lecture pairs without reward
        document_of_upload = aliased(documents)
        upload_inner = aliased(uploads)
        if self.only_count_published:
            timestamp_filter = and_(
                # mind the grace period
                documents.c.published_on != None,  # noqa: E711
                documents.c.published_on < end_of_considered_timespan,
            )
        else:
            timestamp_filter = or_(
                # mind the grace period
                upload_inner.c.created < end_of_considered_timespan,
                # also count non-upload documents (null due to outer join)
                # => probably shouldn't appear in practice, but ensures
                # the behavior is consistent to `rewards_for_lectures`
                upload_inner.c.created == None,  # noqa: E711
            )

        # create condition to filter for documents in the same category
        category_clauses = [
            document_of_upload.c.document_type == documents.c.document_type
        ]
        if self.reward_per_language:
            category_clauses.append(
                document_of_upload.c.languages == documents.c.languages
            )

        inner_stmt = (
            select(uploads.c.upload_id, upload_lecture.c.lecture_id)
            .select_from(
                uploads.join(
                    document_of_upload,
                    uploads.c.document_id
                    == document_of_upload.c.document_id,
                )
                .join(
                    upload_lecture,
                    uploads.c.upload_id == upload_lecture.c.upload_id,
                )
                # for each lecture of the upload, get all documents
                # of the lecture
                .join(
                    document_lecture,
                    upload_lecture.c.lecture_id
                    == document_lecture.c.lecture_id,
                )
                .join(
                    documents,
                    document_lecture.c.document_id == documents.c.document_id,
                )
                .outerjoin(
                    upload_inner,
                    documents.c.document_id == upload_inner.c.document_id,
                )
            )
            .where(
                uploads.c.upload_id.in_(upload_ids),
                # we only want the category of the requested upload
                *category_clauses,
                # don't count yourself
                document_of_upload.c.document_id != documents.c.document_id,
                timestamp_filter,
            )
            .group_by(uploads.c.upload_id, upload_lecture.c.lecture_id)
            .having(func.count() >= self.num_rewarded)
        )

        # Use the outer statement to invert the result. Note that the structure
        # of the join results in the desired or-semantics (i.e., an upload has
        # a reward if any of its lectures permits a reward)
        stmt = (
            select(uploads.c.upload_id)
            .distinct()
            .select_from(uploads)
            .join(
                upload_lecture,
                uploads.c.upload_id == upload_lecture.c.upload_id,
            )
            .where(
                uploads.c.upload_id.in_(upload_ids),
                not_(tuple_(
                    upload_lecture.c.upload_id, upload_lecture.c.lecture_id
                ).in_(inner_stmt)),
            )
        )
        available = set(connection.execute(stmt).scalars())
        return [(u_id in available) for u_id in upload_ids]

    def reward_value(self, upload_id: UploadId) -> Money:
        return self.value
