"""Provides a schema with the full API for use in tests."""

import strawberry
from strawberry.schema.config import StrawberryConfig

from squeak_api.document import OralExam, WrittenExam
from squeak_api.metadata import metadata_types
from squeak_api.scalars import scalar_map
from squeak_api.schema import Mutation, Query, Subscription
from squeak_api.utils.mask_errors import MASK_ERRORS

schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
    types=[WrittenExam, OralExam] + metadata_types,
    # don't use the `InitializeDBSchema` extension
    extensions=[MASK_ERRORS],
    config=StrawberryConfig(scalar_map=scalar_map),
)
