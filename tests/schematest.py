"""Provides a schema with the full API for use in tests."""

import strawberry

from squeak_api.document import OralExam, WrittenExam
from squeak_api.schema import Mutation, Query
from squeak_api.utils.mask_errors import MaskErrors

schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    types=[WrittenExam, OralExam],
    # don't use the `InitializeDBSchema` extension
    extensions=[MaskErrors],
)
