from pydantic import BaseModel


class ConfirmDevice(BaseModel):
    """Explicit confirmation of a destructive command: the caller repeats the
    name of the device it is about to change."""

    confirm_name: str


class CommandQueuedOut(BaseModel):
    ok: bool = True
    command_id: str
