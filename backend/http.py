import json

from fastapi import Request
from fastapi.routing import APIRoute

from .errors import field_error, invalid_fields, pointer


def reject_json_constant(value: str):
    raise ValueError(f"{value} is not a JSON value")


class UTF8Request(Request):
    async def json(self):
        data = (await self.body()).decode("utf-8-sig")
        payload = json.loads(data, parse_constant=reject_json_constant)
        # An escaped unpaired surrogate parses in Python but cannot appear in a UTF-8 response.
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return payload


class JSONRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            return await handler(UTF8Request(request.scope, request.receive))

        return handle


def reject_query_fields(request: Request):
    if request.query_params:
        raise invalid_fields(*(
            field_error(pointer(("query", field)), "unknown_field", "Неизвестное поле")
            for field in request.query_params
        ))


def reject_duplicate_query_fields(request: Request):
    duplicates = [field for field in request.query_params if len(request.query_params.getlist(field)) > 1]
    if duplicates:
        raise invalid_fields(*(
            field_error(pointer(("query", field)), "duplicate", "Параметр не должен повторяться")
            for field in duplicates
        ))
