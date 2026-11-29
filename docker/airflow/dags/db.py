"""The transaction helper of the Python steps that write into the warehouse (simulation, game views)."""

from contextlib import contextmanager


@contextmanager
def transaction(conn):
    """Commit on success, roll back on error. (psycopg 3's `with conn:` would also close the connection.)"""
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()
