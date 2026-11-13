"""
Provides functionality for handling requests for document files via XSendfile.
"""

import os
from uuid import UUID

from sqlalchemy import select  # type: ignore[import]
from starlette import status
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from squeak_api.files import ORIGINAL, PREVIEW, PROCESSED
from squeak_api.utils.general import join_urls

from . import cfg, database
from .context import get_context_for_request
from .database import document_lecture, documents, lectures
from .permission import Permission
from .scalars import DocumentId
from .utils.ip_subnet import is_ip_in_any_subnet_or_default


def handle_file_request_for_document(
    request: Request, allow_public_access: bool, suffix: str
) -> Response:
    """
    Handles the request for a document via XSendfile, using Starlette.

    Returns 404 if the document does not exist. For documents that are not
    publicly downloadable, we require authentication and return 403 if the
    client does not have the necessary permissions.
    """

    assert cfg.files.xsendfile and request.method == "GET"
    document_id = DocumentId(UUID(request.path_params['id']))

    database._initialize_schema_lazy()
    with database.connect() as connection:
        stmt = select(
            documents.c.public,
            documents.c.downloadable,
            documents.c.exam_date,
            lectures.c.name,
        ).select_from(
            documents.join(
                document_lecture,
                documents.c.document_id
                == document_lecture.c.document_id,
            ).join(
                lectures,
                document_lecture.c.lecture_id
                == lectures.c.lecture_id,
            )
        ).order_by(
            lectures.c.name
        ).where(
            documents.c.document_id == document_id
        )
        # include only the (alphabetically) first lecture of the document
        row = connection.execute(stmt).first()

        context = get_context_for_request(request)
        client_ip = context.request.client.host

        is_whitelisted_ip = is_ip_in_any_subnet_or_default(client_ip, cfg.files.download_ip_whitelist, True)

        # check authentication (for documents that are not publicly
        # downloadable)
        if (
            not allow_public_access
            or row is None
            or not row.downloadable
            or not row.public
            or not is_whitelisted_ip
        ):
            context = get_context_for_request(request)
            access_allowed = context.actor.has_permissions(
                Permission.ACCESS_INTERNAL_DOCUMENT_DATA
            )

            if not access_allowed:
                return PlainTextResponse(
                    "Authentication required.\n"
                    "Permission: ACCESS_INTERNAL_DOCUMENT_DATA",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

        # check whether document exists
        if row is None:
            return PlainTextResponse(
                f"Document with id {document_id} does not exist.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        file_path = os.path.join(
            cfg.files.xsendfile.path,
            cfg.files.file_handler.get_relative_path(document_id, suffix),
        )
        # we provide a human-readable filename (which is also sortable by date)
        lecture_name = row.name.replace(" ", "_")
        lecture_date = row.exam_date.isoformat()
        filename = f'{lecture_name}_{lecture_date}_{str(document_id)[0:4]}.pdf'
        return Response(
            media_type="application/pdf",
            headers={
                cfg.files.xsendfile.header: file_path,
                "Content-Disposition": f'inline; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition"
            },
        )


def handle_file_request_without_document(
    request: Request, suffix: str
) -> Response:
    """
    Handles the file request via XSendfile, using Starlette. The request might
    use an id where no associated document exists (e.g. for previews).

    Returns 404 if the file does not exist.
    """

    assert cfg.files.xsendfile and request.method == "GET"
    document_id = DocumentId(UUID(request.path_params['id']))

    file_path = os.path.join(
        cfg.files.xsendfile.path,
        cfg.files.file_handler.get_relative_path(document_id, suffix),
    )
    filename = f"{document_id}.pdf"
    return Response(
        media_type="application/pdf",
        headers={
            cfg.files.xsendfile.header: file_path,
            "Content-Disposition": f'inline; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition"
        },
    )


def xsendfile_route(file_kind: str = PROCESSED) -> Route:
    """
    Returns the Starlette route for document requests via XSendfile.
    Supports one route for the processed files and one for the original files.
    """

    assert cfg.files.xsendfile
    if file_kind == PROCESSED:
        allow_public_access = True
    elif file_kind == ORIGINAL:
        allow_public_access = False
    else:
        assert file_kind == PREVIEW
    path = "/" + join_urls(cfg.files.xsendfile.routes[file_kind], "{id}")

    def handle_request(request: Request) -> Response:
        if file_kind in [PROCESSED, ORIGINAL]:
            return handle_file_request_for_document(
                request, allow_public_access, file_kind
            )
        else:
            return handle_file_request_without_document(request, file_kind)

    return Route(path, endpoint=handle_request, methods=["GET"])
