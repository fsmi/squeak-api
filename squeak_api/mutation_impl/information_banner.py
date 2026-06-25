"""
Implementation of mutation endpoints related to orders.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Any, List, Optional

from sqlalchemy import select, insert, update, delete  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.types import Info

from squeak_api import database
from squeak_api.context import GQLContext
from squeak_api.database import insert_if_not_empty, update_if_not_empty
from squeak_api.error import (DataKind, GeneralError, InvalidIdError, map_error, possible_errors)
from squeak_api.information_banner import InformationBanner, InformationBannerTextInput, InformationBannerType
from squeak_api import models
from squeak_api.order import Order
from squeak_api.scalars import InformationBannerId

import datetime

# define possible errors
create_information_banner_errors = (InvalidIdError, GeneralError)
update_information_banner_errors = (InvalidIdError, GeneralError)
delete_information_banner_errors = (InvalidIdError,)


@possible_errors(error_codes=[
    "INVALID_LANGUAGE"
])
def create_information_banner(
    start_time: datetime.datetime,
    texts: List[InformationBannerTextInput],
    type: InformationBannerType,
    end_time: Optional[datetime.datetime] = None,
    visible_after: Optional[datetime.datetime] = None,
) -> InformationBanner | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                insert(models.InformationBanner)
                .values(
                    creation_time=datetime.datetime.now(datetime.UTC),
                    start_time=start_time,
                    end_time=end_time,
                    kind=type.to_db_str(),
                    visible_after=visible_after
                )
                .returning(models.InformationBanner)
            )

            row = connection.execute(stmt).one()
            result = InformationBanner.from_db(row)

            insert_if_not_empty(
                connection,
                models.InformationBannerContent.__table__,
                [text.to_db_dict(result.id) for text in texts],
            )

            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_information_banner_errors)


@possible_errors(error_codes=[
    "INVALID_ID"
])
def update_information_banner(
    id: InformationBannerId,
    type: Optional[InformationBannerType] = None,
    texts: List[InformationBannerTextInput] = [],
    start_time: Optional[datetime.datetime] = None,
    end_time: Optional[datetime.datetime] = None,
    visible_after: Optional[datetime.datetime] = None,
) -> Order | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            values = {  }
            if start_time is not None:
                values["start_date"] = start_time
            if end_time is not None:
                values["end_date"] = end_time
            if type is not None:
                values["kind"] = type.to_db_str()
            if visible_after is not None:
                values["visible_after"] = visible_after
            stmt = (
                update(models.InformationBanner)
                .where(models.InformationBanner.banner_id == id)
                .values(end_time=end_time, visible_after=visible_after, start_time=start_time, kind=type.to_db_str())
                .returning(models.InformationBanner)
            )
            row = connection.execute(stmt).one()
            result = InformationBanner.from_db(row)

            if len(texts) > 0:
                for text in texts:
                    stmt = (
                        update(models.InformationBannerContent)
                        .where(models.InformationBannerContent.banner_id == id, models.InformationBannerContent.language_code == text.language_code)
                        .values(content=text.text, title=text.title)
                    )
                    connection.execute(stmt)
            connection.commit()

            return result

        except Exception as e:
            print(e)
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.INFORMATION_BANNER, id)
            return map_error(
                e, update_information_banner_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID"])
async def delete_information_banner(
    info: Info[GQLContext, Any], id: InformationBannerId
) -> Order | InvalidIdError:
    with database.connect() as connection:
        try:
            stmt = (
                select(models.InformationBanner)
                .where(models.InformationBanner.banner_id == id)
            )
            result = InformationBanner.from_model(connection.execute(stmt).one())
            # load data so that the order can be returned after deletion
            await result.load_eagerly(info.context)

            connection.execute(delete(models.InformationBannerContent).where(models.InformationBannerContent.banner_id == id))
            connection.execute(delete(models.InformationBanner).where(models.InformationBanner.banner_id == id))

            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.INFORMATION_BANNER, id)
            return map_error(
                e, delete_information_banner_errors, {NoResultFound: invalid_id}
            )

