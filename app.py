"""WSGI entrypoint for the existing campus portal HTTP handlers."""

from functools import cache
from http import HTTPStatus
from io import BytesIO
import os

from flask import Flask, Response, request
import psycopg

from server import AppHandler, DATABASE_URL, ON_VERCEL, init_db

app = Flask(__name__, static_folder=None)


@cache
def initialize_hosted_database():
    init_db()


class FunctionRequest(AppHandler):
    def __init__(self):
        self.command = request.method
        self.path = request.path
        if request.query_string:
            self.path += "?" + request.query_string.decode("latin-1")
        self.headers = request.headers
        self.rfile = request.stream
        self.wfile = BytesIO()
        self.status = HTTPStatus.OK
        self.response_headers = []

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, keyword, value):
        if keyword.lower() != "connection":
            self.response_headers.append((keyword, value))

    def end_headers(self):
        pass

    def log_error(self, format, *args):
        app.logger.warning(format, *args)


@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT"], provide_automatic_options=False)
@app.route("/<path:path>", methods=["GET", "POST", "PUT"], provide_automatic_options=False)
def dispatch(path):
    handler = FunctionRequest()
    method = "GET" if request.method == "HEAD" else request.method
    try:
        if ON_VERCEL and path.startswith("api/"):
            if not DATABASE_URL or len(os.environ.get("CCMS_ADMIN_PASSWORD", "").strip()) < 16:
                raise psycopg.OperationalError("Hosted database settings are incomplete.")
            initialize_hosted_database()
        getattr(handler, f"do_{method}")()
    except psycopg.Error:
        app.logger.warning("PostgreSQL request failed.")
        if path.startswith("api/"):
            handler = FunctionRequest()
            if path == "api/health":
                handler.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "error", "database": "postgresql"})
            else:
                handler.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Database unavailable."})
        else:
            raise
    return Response(handler.wfile.getvalue(), status=handler.status, headers=handler.response_headers)
