import logging


class HideSignInCodes(logging.Filter):
    """Uvicorn writes the whole address of every request. The code of a provider must not end up in a log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) > 2 and "/auth/social/" in str(args[2]):
            record.args = (*args[:2], str(args[2]).partition("?")[0], *args[3:])
        return True


def hide_sign_in_codes() -> None:
    logging.getLogger("uvicorn.access").addFilter(HideSignInCodes())
