import strawberry

from . import cfg
from .utils.gql_annotations import gql_field, gql_type


@gql_type
class Config:
    @gql_field
    def site_name(self) -> str:
        return cfg.general.site_name


@gql_type
class Query:
    @gql_field
    def config(self) -> Config:
        return Config()


schema = strawberry.Schema(query=Query)
