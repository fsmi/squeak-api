"""
CLI utilities for squeak.

Implements functionality that is required or useful for deployment and
administration of squeak. Most of this is (intentionally) not achievable
through the API endpoints.
"""

import argparse
import logging
import sys
from datetime import datetime
from logging import Logger
from typing import (BinaryIO, Callable, Dict, Iterable, List, Optional, Tuple,
                    TypeVar)
from uuid import UUID

from sqlalchemy import func, not_, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api.scalars import DocumentId  # type: ignore[import]

from . import cfg, database, files
from .database import (all_deposits, deposit_lecture, document_examiner,
                       document_lecture, documents, exam_requests, examiners,
                       lectures, order_document, orders, printers,
                       transactions, uploads, users)
from .document import DocumentType
from .error import MetadataError
from .files import FileInfo
from .metadata import metadata_from_db_as_result, split_data
from .mutation_impl.common import (FileBackup, cleanup_document,
                                   delete_document_impl,
                                   update_document_file_impl)
from .order import OrderState

T = TypeVar("T")


def _either_or(left: Optional[T], right: T) -> T:
    if left is not None:
        return left
    else:
        return right


def _check_document_exists(con: Connection, document_id: DocumentId) -> None:
    exists = con.execute(
        select(documents.c.document_id)
        .select_from(documents)
        .where(documents.c.document_id == document_id)
    ).one_or_none()
    if not exists:
        raise RuntimeError(
            f"document {document_id} does not exists"
        )


def get_file(args: argparse.Namespace) -> None:
    document_id = args.document_id
    suffix = files.PROCESSED
    if args.original:
        suffix = files.ORIGINAL
    elif args.suffix is not None:
        suffix = args.suffix
    with cfg.files.file_handler.get_file(document_id, suffix) as file:
        # doesn't seem like python has a simple way to do this in streaming
        # fashion
        sys.stdout.buffer.write(file.read())
        sys.stdout.flush()


def update_file(
    con: Connection,
    document_id: DocumentId,
    file: Optional[BinaryIO],
    size: int,
) -> None:
    _check_document_exists(con, document_id)
    try:
        old_files = FileBackup(document_id)
        update_document_file_impl(
            con, old_files, document_id, file, size
        )
        con.commit()
    except Exception as e:
        con.rollback()
        old_files.restore()
        raise e


def set_file(args: argparse.Namespace) -> None:
    if args.suffix is not None:
        with open(args.file, "rb") as file:
            cfg.files.file_handler.set_file(
                args.document_id, file.read(), args.suffix
            )
    else:
        with database.connect() as con, open(args.file, "rb") as file:
            size = _either_or(args.max_size, cfg.files.max_size)
            update_file(con, args.document_id, file, size)


def rm_file(args: argparse.Namespace) -> None:
    if args.suffix is not None:
        cfg.files.file_handler.delete_file(args.document_id, args.suffix)
    else:
        with database.connect() as con:
            update_file(con, args.document_id, None, 0)


def cleanup_db(args: argparse.Namespace) -> None:
    cleanup_db_impl(
        args.quiet, args.simulate, args.list_ids, args.kind, args.days
    )


def cleanup_db_impl(
    quiet: bool,
    simulate: bool = False,
    list_ids: bool = False,
    kind: Optional[str] = None,
    days: Optional[int] = None,
) -> None:
    def get_output(id_list: List[UUID | str]) -> str:
        if list_ids:
            return ", ".join([str(id) for id in id_list])
        else:
            return str(len(id_list))

    # Note: if the config value for `days` is zero and not explicitly
    # overridden via the CLI argument, nothing is deleted. This is ensured by
    # the XXX_days > 0 condition
    output = {}
    with database.connect() as con:
        # handle orders
        order_days = _either_or(days, cfg.cleanup.pending_orders)
        if (order_days > 0 or days == 0) and kind in [None, "orders"]:
            stmt = (
                select(orders.c.order_id)
                .select_from(orders)
                .where(
                    func.date_part(
                        "day", func.now() - orders.c.last_updated
                    ) >= order_days,
                    orders.c.state == OrderState.PENDING.to_db_str()
                )
            )
            ids_to_delete = con.execute(stmt).scalars().all()
            if not simulate:
                con.execute(order_document.delete().where(
                    order_document.c.order_id.in_(ids_to_delete)
                ))
                con.execute(orders.delete().where(
                    orders.c.order_id.in_(ids_to_delete)
                ))
                con.commit()
            output["orders"] = get_output(ids_to_delete)

        # handle deposits
        deposit_days = _either_or(days, cfg.cleanup.deleted_deposits)
        if (deposit_days > 0 or days == 0) and kind in [None, "deposits"]:
            stmt = (
                select(all_deposits.c.deposit_id)
                .select_from(all_deposits)
                .where(
                    # we need `!=` since sqlalchemy can not overload `is not`
                    all_deposits.c.deleted != None,  # noqa: E711
                    func.date_part(
                        "day", func.now() - all_deposits.c.deleted
                    ) >= deposit_days,
                )
            )
            ids_to_delete = con.execute(stmt).scalars().all()
            if not simulate:
                con.execute(deposit_lecture.delete().where(
                    deposit_lecture.c.deposit_id.in_(ids_to_delete)
                ))
                con.execute(all_deposits.delete().where(
                    all_deposits.c.deposit_id.in_(ids_to_delete)
                ))
                con.commit()
            output["deposits"] = get_output(ids_to_delete)

        # handle documents
        document_days = _either_or(days, cfg.cleanup.non_public_documents)
        if (document_days > 0 or days == 0) and kind in [None, "documents"]:
            stmt = (
                select(documents.c.document_id)
                .select_from(documents)
                .where(
                    not_(documents.c.public),
                    func.date_part(
                        "day", func.now() - documents.c.last_updated
                    ) >= document_days,
                    not_(documents.c.document_id.in_(
                        select(
                            order_document.c.document_id
                        ).select_from(order_document)
                    )),
                )
            )
            ids_to_delete = con.execute(stmt).scalars().all()
            if not simulate:
                for document_id in ids_to_delete:
                    delete_document_impl(con, document_id)
                    cleanup_document(document_id)
                    con.commit()
            output["documents"] = get_output(ids_to_delete)

        # handle lectures
        if kind in [None, "lectures"]:
            stmt = (
                select(lectures.c.lecture_id)
                .select_from(lectures)
                .where(
                    not_(lectures.c.validated),
                    not_(lectures.c.lecture_id.in_(
                        select(
                            document_lecture.c.lecture_id
                        ).select_from(document_lecture)
                    )),
                    not_(lectures.c.lecture_id.in_(
                        select(
                            deposit_lecture.c.lecture_id
                        ).select_from(deposit_lecture)
                    )),
                )
            )
            ids_to_delete = con.execute(stmt).scalars().all()
            if not simulate:
                con.execute(lectures.delete().where(
                    lectures.c.lecture_id.in_(ids_to_delete)
                ))
                con.commit()
            output["lectures"] = get_output(ids_to_delete)

        # handle examiners
        if kind in [None, "examiners"]:
            stmt = (
                select(examiners.c.examiner_id)
                .select_from(examiners)
                .where(
                    not_(examiners.c.validated),
                    not_(examiners.c.examiner_id.in_(
                        select(
                            document_examiner.c.examiner_id
                        ).select_from(document_examiner)
                    )),
                )
            )
            ids_to_delete = con.execute(stmt).scalars().all()
            if not simulate:
                con.execute(examiners.delete().where(
                    examiners.c.examiner_id.in_(ids_to_delete)
                ))
                con.commit()
            output["examiners"] = get_output(ids_to_delete)

        # handle user data
        user_days = _either_or(days, cfg.cleanup.user_data)
        if (user_days > 0 or days == 0) and kind in [None, "user_data"]:
            stmt = (
                select(users.c.identifier)
                .select_from(users)
                .where(
                    func.date_part(
                        "day", func.now() - users.c.last_login
                    ) >= user_days,
                    not_(users.c.identifier.in_(
                        select(uploads.c.assigned_user)
                        .select_from(uploads)
                    )),
                    not_(users.c.identifier.in_(
                        select(exam_requests.c.assigned_user)
                        .select_from(exam_requests)
                    )),
                    not_(users.c.identifier.in_(
                        select(transactions.c.username)
                        .select_from(transactions)
                    )),
                )
            )
            usernames_to_delete = con.execute(stmt).scalars().all()
            if not simulate:
                con.execute(users.delete().where(
                    users.c.identifier.in_(usernames_to_delete)
                ))
                con.commit()
            output["user_data"] = get_output(usernames_to_delete)

        # output result
        if not quiet:
            if not list_ids:
                summary = "deleted entries: " + ", ".join(
                    [f"{key}={val}" for key, val in output.items()]
                )
                print(summary)
            elif kind is None:
                for key, val in output.items():
                    print(f"deleted {key}: {val}")
            elif len(output) > 0:
                assert len(output) == 1
                _, val = output.popitem()
                print(val)


def get_unassociated_files() -> Tuple[List[FileInfo], List[FileInfo]]:
    with database.connect() as con:
        stmt = select(
            documents.c.document_id, documents.c.file_exists
        ).select_from(documents)
        # load all information about the documents in a dict
        # (note: this needs a bit of memory, but is fast)
        mapping = {id: exists for id, exists in con.execute(stmt)}

    without_document = []
    should_not_exist = []
    for info in cfg.files.file_handler.iter_all_files():
        if info.document_id not in mapping:
            without_document.append(info)
        elif (
            # other kinds of files might be valid
            info.suffix in [files.PROCESSED, files.ORIGINAL]
            and not mapping[info.document_id]
        ):
            should_not_exist.append(info)
    return without_document, should_not_exist


def get_documents_with_missing_file() -> List[DocumentId]:
    with database.connect() as con:
        result = []
        stmt = (
            select(documents.c.document_id)
            .select_from(documents)
            .where(documents.c.file_exists)
        )
        file_handler = cfg.files.file_handler
        for document_id in con.execute(stmt).scalars():
            try:
                with (
                    file_handler.get_file(document_id),
                    file_handler.get_file(document_id, files.ORIGINAL),
                ):
                    pass
            except FileNotFoundError:
                result.append(document_id)
    return result


def get_documents_with_invalid_metadata() -> List[Tuple[DocumentId, str]]:
    """Returns a list of documents and the missing/erroneous metadata keys."""

    with database.connect() as con:
        result = []
        stmt = (
            select(
                documents.c.document_id,
                documents.c.document_type,
                documents.c.data,
            )
            .select_from(documents)
            .where(documents.c.data != {})
        )
        for document_id, d_type, data in con.execute(stmt):
            document_type = DocumentType.from_db_str(d_type)
            err = metadata_from_db_as_result(
                document_id, document_type, data, catch_exceptions=True
            )
            if isinstance(err, MetadataError):
                result.append((document_id, err.key))
    return result


def cleanup_files(args: argparse.Namespace) -> None:
    cleanup_files_impl(args.quiet, args.days)


def cleanup_files_impl(quiet: bool, days: Optional[int] = None) -> None:
    cleanup_days = _either_or(days, cfg.cleanup.unreferenced_files)
    without_document, should_not_exist = get_unassociated_files()
    if cleanup_days > 0 or days == 0:
        n_deleted = 0
        for info in (without_document + should_not_exist):
            if (datetime.now() - info.last_modified).days >= cleanup_days:
                cfg.files.file_handler.delete_file(
                    info.document_id, info.suffix
                )
                n_deleted += 1
        if not quiet:
            print(f"deleted {n_deleted} files")


def remove_metadata(args: argparse.Namespace) -> None:
    document_id = None if args.all_invalid else args.document_id
    update_metadata_impl(document_id, args.quiet, lambda d_type, metadata: {})


def fill_metadata(args: argparse.Namespace) -> None:
    prefix = cfg.documents.metadata_prefix

    def set_metadata_default(
        d_type: DocumentType, metadata: Dict[str, str]
    ) -> Dict[str, str]:
        param_def = cfg.documents.metadata_definition(d_type)
        result = {k: v for (k, v) in metadata.items()}
        for definition in param_def.values():
            key = f"{prefix}{definition.key}"
            if not definition.optional and key not in metadata:
                result[key] = definition.type.default_value().to_json()
        return result

    document_id = None if args.all_invalid else args.document_id
    update_metadata_impl(document_id, args.quiet, set_metadata_default)


def update_metadata_impl(
    document_id: Optional[DocumentId],
    quiet: bool,
    update_fn: Callable[[DocumentType, Dict[str, str]], Dict[str, str]]
) -> None:
    if document_id is None:
        document_list = [
            id for (id, _) in get_documents_with_invalid_metadata()
        ]
    else:
        document_list = [document_id]

    with database.connect() as con:
        for d_id in document_list:
            stmt = (
                select(documents.c.document_type, documents.c.data)
                .select_from(documents)
                .where(documents.c.document_id == d_id)
            )
            d_type, data = con.execute(stmt).one()
            document_type = DocumentType.from_db_str(d_type)
            other_data, metadata = split_data(data)
            new_data = dict(**other_data, **update_fn(document_type, metadata))
            con.execute(
                documents.update()
                .where(documents.c.document_id == d_id)
                .values(data=new_data)
            )
            if not quiet:
                print(f"updated {d_id}")
        con.commit()


def check(args: argparse.Namespace) -> None:
    all_good = check_impl(args.quiet, args.error)
    if all_good and not args.quiet:
        print("check successful: no issues found")


def _print_or_log(
    logger: Optional[Logger], level: int, msg: str, list: Iterable[str]
) -> None:
    if logger is not None:
        logger.log(level, f"{msg} {','.join(list)}")
    else:
        if level == logging.ERROR:
            prefix = "ERROR: "
        else:
            assert level == logging.WARNING
            prefix = "WARNING: "
        print(f"{prefix}{msg}\n{','.join(list)}")


def check_impl(
    quiet: bool, immediate_error: bool = False, logger: Optional[Logger] = None
) -> bool:
    """
    Returns true if no issue is found, false in case of warnings and raises an
    RuntimeError if a hard error is encountered.
    """
    # this is also used at server startup, therefore printing via the logger
    # needs to be supported

    without_document, should_not_exist = get_unassociated_files()
    if len(without_document) > 0 and not quiet:
        _print_or_log(
            logger, logging.WARNING,
            "files where no associated document exists:",
            (f"{info.document_id}{info.suffix}" for info in without_document),
        )
    if len(should_not_exist) > 0 and not quiet:
        _print_or_log(
            logger, logging.WARNING,
            "files where associated document exists, but file should not "
            "exist according to database:",
            (f"{info.document_id}{info.suffix}" for info in should_not_exist),
        )

    missing_file = get_documents_with_missing_file()
    if len(missing_file) > 0 and not quiet:
        _print_or_log(
            logger, logging.ERROR,
            "found documents where file does not exist:",
            (str(document_id) for document_id in missing_file),
        )
    if len(missing_file) > 0:
        raise RuntimeError(
            "found documents where file does not exist\n\n"
            "Note: use `python3 -m squeak_api set-file` to manually set a file"
        )

    invalid_metadata = get_documents_with_invalid_metadata()
    if len(invalid_metadata) > 0 and not quiet:
        _print_or_log(
            logger, logging.ERROR,
            "found documents with invalid metadata:",
            (f"{d_id}(key={key})" for d_id, key in invalid_metadata),
        )
    if len(invalid_metadata) > 0:
        raise RuntimeError(
            "found documents with invalid metadata\n\n"
            "Note: fix via `python3 -m squeak_api rm-metadata/fill-metadata`"
        )

    with database.connect() as con:
        stmt = select(
            printers.c.printer_id, printers.c.display_name
        ).select_from(printers)
        unavailable = [
            (p_id, name) for p_id, name in con.execute(stmt)
            if not cfg.printing.printer_connection.printer_available(p_id)
        ]
        if len(unavailable) > 0 and not quiet:
            _print_or_log(
                logger, logging.WARNING,
                "unavailable printers:",
                (f"{name} ({p_id})" for p_id, name in unavailable),
            )

    all_good = (
        len(without_document) == 0
        and len(should_not_exist) == 0
        and len(unavailable) == 0
    )
    if not all_good and immediate_error:
        raise RuntimeError(
            "integrity check failed, found at least one issue (note: using -e)"
        )
    return all_good


def periodic(args: argparse.Namespace) -> None:
    if not args.quiet:
        print(datetime.now().isoformat())
    check_impl(args.quiet, args.error)
    if args.files:
        cleanup_files_impl(args.quiet)
    cleanup_db_impl(args.quiet)


def parse_cli_args() -> argparse.Namespace:
    """The parsed command can be executed via `args.func(args)`."""

    def setup_shared_args(
        parser: argparse.ArgumentParser, quiet: bool
    ) -> None:
        verbosity = parser.add_mutually_exclusive_group()
        if quiet:
            verbosity.add_argument(
                "-q", "--quiet",
                action="store_true",
                help="suppress output (except for errors)",
            )
        parser.add_argument(
            "-c", "--config",
            default="config.cfg",
            help="the squeak configuration file that is used "
            "(default: config.cfg)",
        )
        verbosity.add_argument(
            "-v", "--verbose", "--logging",
            action="store_true",
            help="print additional logging output (DEBUG level)",
        )

    parser = argparse.ArgumentParser(
        description="Utility for squeak that provides different subcommands. "
        "Use a subcommand with the -h flag for more details.\n\n"
        "A squeak config file is required for initialization, which can be "
        "specified with -c.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        title="subcommand summary", metavar="COMMAND", required=True
    )

    # get-file command
    sub = subparsers.add_parser(
        "get-file",
        help="get the file of a document",
        description="Prints the PDF file of the specified document to stdout. "
        "Returns the processed file by default (change with -o/-s).",
    )
    sub.add_argument("document_id", type=UUID, help="UUID of the document")
    group = sub.add_mutually_exclusive_group()
    group.add_argument(
        "-o", "--original", action="store_true",
        help="return the original file instead of the processed variant",
    )
    group.add_argument(
        "-s", "--suffix", type=str, default=None,
        help="use a specific file suffix",
    )
    setup_shared_args(sub, quiet=False)
    sub.set_defaults(func=get_file)

    # set-file command
    sub = subparsers.add_parser(
        "set-file",
        help="set the file of a document",
        description="Set the PDF file of the specified document. Per default, "
        "this includes processing the file and updating the database entry.\n"
        "\n"
        "Alternatively, the file can be set directly by using -s. (This does "
        "not update the number of pages in the database or cached data!)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub.add_argument("document_id", type=UUID, help="UUID of the document")
    sub.add_argument("file", type=str, help="path to PDF file")
    group = sub.add_mutually_exclusive_group()
    group.add_argument(
        "-m", "--max-size", type=int, default=None,
        help="maximum allowed file size in kilyobyte (default: from config)",
    )
    group.add_argument(
        "-s", "--suffix", type=str, default=None,
        help="use a specific file suffix to write the file directly (without "
        "updating the database)",
    )
    setup_shared_args(sub, quiet=False)
    sub.set_defaults(func=set_file)

    # rm-file command
    sub = subparsers.add_parser(
        "rm-file",
        help="delete the file of a document",
        description="Deletes the PDF file of the specified document. Per "
        "default, this includes updating the database entry.\n"
        "\n"
        "A specific file can be deleted by using -s. (Which does not update "
        "the database or cached data!)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub.add_argument("document_id", type=UUID, help="UUID of the document")
    sub.add_argument(
        "-s", "--suffix", type=str, default=None,
        help="use a specific file suffix to delete the file directly",
    )
    setup_shared_args(sub, quiet=False)
    sub.set_defaults(func=rm_file)

    # remove-metadata command
    sub = subparsers.add_parser(
        "rm-metadata",
        help="remove metadata of documents",
        description="Removes all metadata of the specified document. This is "
        "useful when updating metadata definitions, so that the document is "
        "valid again (although without metadata).\n"
        "Use -a to remove the metadata of all documents with invalid metadata,"
        " as printed by the 'check' command.\n"
        "\n"
        "Note: This won't update the PDF file of the document.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = sub.add_mutually_exclusive_group()
    group.add_argument(
        "-a", "--all-invalid", action="store_true",
        help="all documents with invalid metadata",
    )
    group.add_argument(
        "-d", "--document-id", type=UUID, help="UUID of the document"
    )
    setup_shared_args(sub, quiet=True)
    sub.set_defaults(func=remove_metadata)

    # fill-metadata command
    sub = subparsers.add_parser(
        "fill-metadata",
        help="fill missing metadata of documents with defaults",
        description="Fill missing metadata of the specified document with "
        "default values. This is useful when updating metadata definitions, "
        "so that the document is valid again.\n"
        "Use -a to fill the metadata of all documents with invalid metadata, "
        "as printed by the 'check' command.\n"
        "\n"
        "Note: This won't update the PDF file of the document.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = sub.add_mutually_exclusive_group()
    group.add_argument(
        "-a", "--all-invalid", action="store_true",
        help="all documents with invalid metadata",
    )
    group.add_argument(
        "-d", "--document-id", type=UUID, help="UUID of the document"
    )
    setup_shared_args(sub, quiet=True)
    sub.set_defaults(func=fill_metadata)

    # check command
    sub = subparsers.add_parser(
        "check",
        help="perform integrity check",
        description="Performs different integrity checks, printing warnings "
        "for non-critical issues and raising an error if a critical issue is "
        "found.\n"
        " - files where no associated document exists (warning)\n"
        " - files where associated document exists, but file should not exist "
        "according to database (warning)\n"
        " - documents where file does not exist (error)\n"
        " - documents with invalid metadata (error)\n"
        " - unavailable printers (warning)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub.add_argument(
        "-e", "--error", action="store_true",
        help="raise an error if any issue is encountered (that would "
        "otherwise be a warning)",
    )
    setup_shared_args(sub, quiet=True)
    sub.set_defaults(func=check)

    # cleanup-db command
    sub = subparsers.add_parser(
        "cleanup-db",
        help="cleanup of database entries that are not needed anymore",
        description="Database cleanup that deletes old entries, which are "
        "(supposedly) not needed anymore.\n"
        " - lectures and examiners that are not validated and not referenced\n"
        "\n"
        "The following data is deleted after a specified number of days "
        "without any update/login:\n"
        " - pending orders\n"
        " - deposits that are marked as deleted\n"
        " - non-public documents\n"
        " - user data that is not referenced\n"
        "\n"
        "The number of days is configurable in the [cleanup] config section "
        "and can be overwritten using the -d parameter.\n"
        "\n"
        "Note: The -s flag allows printing the affected data without actually "
        "deleting it.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub.add_argument(
        "-s", "--simulate", action="store_true",
        help="print output without actually deleting anything",
    )
    sub.add_argument(
        "-l", "--list-ids", action="store_true",
        help="print a list of the IDs of the deleted objects",
    )
    sub.add_argument(
        "-d", "--days", type=int, default=None,
        help="Time to last change after which an entry is deleted, in days "
        "(default: from config). "
        "Not applicable to lectures and examiners.",
    )
    choices = [
        "orders", "deposits", "documents", "lectures", "examiners", "user_data"
    ]
    sub.add_argument(
        "-k", "--kind", type=str, default=None,
        choices=choices, metavar="KIND",
        help=f"cleanup only this kind of data: {{{', '.join(choices)}}}",
    )
    setup_shared_args(sub, quiet=True)
    sub.set_defaults(func=cleanup_db)

    # cleanup-files command
    sub = subparsers.add_parser(
        "cleanup-files",
        help="cleanup unreferenced files",
        description="Deletes files where either no associated document exists "
        "or the associated document exists, but the file should not exist "
        "according to database.\n"
        "\n"
        "Note: Use the 'check' command to print affected files in advance.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub.add_argument(
        "-d", "--days", type=int, default=None,
        help="time to last modification after which a file is deleted, in "
        "days (default: from config)",
    )
    setup_shared_args(sub, quiet=True)
    sub.set_defaults(func=cleanup_files)

    # periodic command
    sub = subparsers.add_parser(
        "periodic",
        help="combines actions that should be permformed periodically (check, "
        "cleanup)",
        description="Intended for cronjobs. Prints a timestamp and performs "
        "'check' and 'cleanup-db'. If -f is used, 'cleanup-files' is also "
        "performed.",
    )
    group = sub.add_mutually_exclusive_group()
    group.add_argument(
        "-f", "--files", action="store_true",
        help="also perform 'cleanup-files'",
    )
    group.add_argument(
        "-e", "--error", action="store_true",
        help="raise an error if any issue is encountered (see 'check')",
    )
    setup_shared_args(sub, quiet=True)
    sub.set_defaults(func=periodic)

    return parser.parse_args()
