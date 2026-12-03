from __future__ import annotations

import logging

from flask import Flask, Response, jsonify, request
from flask.typing import ResponseReturnValue
from werkzeug.exceptions import HTTPException

from stow.domain.errors import (
    BadRequest,
    InternalError,
    NotFound,
    PayloadTooLarge,
    StowError,
)

log = logging.getLogger(__name__)


def is_api_request() -> bool:
    path = request.path
    return path == "/api" or path.startswith("/api/")


def error_response(error: StowError) -> tuple[Response, int]:
    return jsonify({"error": error.to_dict()}), error.http_status


def _plain_error(code: str, message: str, status: int) -> tuple[Response, int]:
    return jsonify({"error": {"code": code, "message": message}}), status


def install_error_handlers(app: Flask) -> None:
    @app.errorhandler(StowError)
    def _handle_stow_error(error: StowError) -> tuple[Response, int]:
        if error.http_status >= 500:
            log.exception("Request failed: %s", error.message)
        return error_response(error)

    @app.errorhandler(HTTPException)
    def _handle_http_error(error: HTTPException) -> ResponseReturnValue:
        if not is_api_request():
            return error.get_response()
        if error.code == 404:
            return error_response(NotFound())
        if error.code == 405:
            return _plain_error("bad_request", "That method isn't allowed here.", 405)
        if error.code == 413:
            return error_response(PayloadTooLarge())
        if error.code == 400:
            return error_response(BadRequest())
        return error_response(InternalError())

    @app.errorhandler(Exception)
    def _handle_unexpected(error: Exception) -> ResponseReturnValue:
        if app.config.get("TESTING"):
            raise error
        log.exception("Unhandled error")
        if is_api_request():
            return error_response(InternalError())
        if isinstance(error, HTTPException):
            return error.get_response()
        return Response("Something went wrong.", status=500, mimetype="text/plain")
