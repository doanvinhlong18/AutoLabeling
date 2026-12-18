from typer import Typer

from entity_matching.representatives.commands import register_representative_commands

app = Typer(no_args_is_help=True, help="Build a representative catalog from an immutable snapshot.")
register_representative_commands(app)
