from . import initialize
from .context import GraphQLWithContext
from .schema import schema

initialize()
application = GraphQLWithContext(
    schema,
    # Strawberrys GraphiQL is implemented through an html file
    # that loads external resources
    graphiql=False,
)
