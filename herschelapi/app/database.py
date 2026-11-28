from typing import Annotated

from fastapi import Depends, Request
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


def create_pool():
    # libpq obtains host, port, database, and credentials from PG* variables.
    return AsyncConnectionPool(
        kwargs={"row_factory": dict_row, "connect_timeout": 3},
        min_size=1,
        max_size=10,
        timeout=5,
        open=False,
    )


def get_pool(request: Request) -> AsyncConnectionPool:
    return request.app.state.pool


Pool = Annotated[AsyncConnectionPool, Depends(get_pool)]
