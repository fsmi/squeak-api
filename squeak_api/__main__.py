from . import database, initialize
from .cli import parse_cli_args

args = parse_cli_args()

initialize(config=args.config)
database.initialize_schema()
args.func(args)
