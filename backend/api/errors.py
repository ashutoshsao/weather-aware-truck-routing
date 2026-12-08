from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


_ROUTING_ERRORS = {
    "no_route": (422, "no_route"),
    "unmatched_location": (422, "unmatched_location"),
    "rate_limited": (503, "provider_rate_limited"),
    "timeout": (504, "provider_timeout"),
}


def error_response(status, code, message):
    return Response({"error": {"code": code, "message": message}}, status=status)


def routing_error_response(error):
    status, code = _ROUTING_ERRORS.get(error.code, (502, "routing_failed"))
    return error_response(status, code, str(error))


def _flatten_fields(detail, prefix=""):
    if isinstance(detail, dict):
        for name, value in detail.items():
            field = f"{prefix}.{name}" if prefix else name
            yield from _flatten_fields(value, field)
    else:
        messages = detail if isinstance(detail, list) else [detail]
        yield prefix or "body", [str(message) for message in messages]


def api_exception_handler(error, context):
    response = exception_handler(error, context)
    if isinstance(error, (ValidationError, ParseError)):
        fields = (
            {"body": ["Provide a valid JSON object."]}
            if isinstance(error, ParseError)
            else dict(_flatten_fields(error.detail))
        )
        response.data = {"error": {
            "code": "invalid_input", "message": "Check the request fields.", "fields": fields,
        }}
    return response
