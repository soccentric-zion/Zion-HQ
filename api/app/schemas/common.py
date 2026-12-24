from typing import Annotated

from pydantic import BaseModel, StringConstraints

GroupName = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
]


class Page(BaseModel):
    total: int
    limit: int
    offset: int
