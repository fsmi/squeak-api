from strawberry.asgi import GraphQL

from . import initialize
from .schema import schema

initialize()
application = GraphQL(
    schema,
    # Strawberrys GraphiQL is implemented through an html file
    # that loads external resources
    graphiql=False,
)
