import logging

from . import database, initialize
from .cli import parse_cli_args

args = parse_cli_args()

if args.verbose:
    logging.basicConfig(
        filename=None,
        level=logging.DEBUG,
        format="%(levelname)s(%(name)s):%(message)s",
    )
else:
    logging.disable(logging.CRITICAL)

initialize(config=args.config)
database.initialize_schema()
args.func(args)
