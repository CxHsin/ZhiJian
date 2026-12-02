"""Per-request streaming callbacks shared by the API and model adapter."""

from contextvars import ContextVar

stream_sink = ContextVar("chat_stream_sink", default=None)


def emit(kind, payload):
    sink = stream_sink.get()
    if sink:
        sink(kind, payload)
