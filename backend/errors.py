class ApiError(Exception):
    def __init__(self, status, code, message, *, fields=(), revision=None):
        super().__init__(message)
        self.status = status
        self.body = {
            "error": {
                "code": code,
                "message": message,
                "fields": list(fields),
                "current_revision": revision,
            }
        }


def field_error(path, code, message):
    return {"path": path, "code": code, "message": message}


def invalid_fields(*fields):
    return ApiError(422, "validation_error", "Проверьте введённые данные", fields=fields)


def pointer(parts):
    return "".join(f"/{str(part).replace('~', '~0').replace('/', '~1')}" for part in parts)
