"""Keeps the public stats endpoints from overloading the app or the database.

All database work of a request runs through :func:`run_guarded`:

- each statement is cancelled by PostgreSQL after ``STATS_TIMEOUT_MS`` and no
  further statement is started once that time has passed for the request
- a query uses a single core (no parallel workers)
- at most ``STATS_MAX_CONCURRENT`` requests run at the same time, counted over
  all gunicorn workers with advisory locks. A request never waits for a slot.
"""

import time

from django.conf import settings
from django.db import OperationalError, connection, transaction
from psycopg2.errors import QueryCanceled
from rest_framework import status
from rest_framework.exceptions import APIException

# first key of the advisory locks, the second one is the number of the slot
LOCK_NAMESPACE = 610


class StatsUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "unavailable"
    # DRF turns this into the Retry-After header
    wait = 5


class StatsBusy(StatsUnavailable):
    default_detail = "Too many statistics requests at the moment, try again later."


class StatsTimeout(StatsUnavailable):
    default_detail = (
        "The query took too long and was cancelled. Narrow it down with more filters."
    )


def _acquire_slot(cursor):
    for slot in range(settings.STATS_MAX_CONCURRENT):
        cursor.execute(
            "SELECT pg_try_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, slot]
        )
        if cursor.fetchone()[0]:
            return
    raise StatsBusy


def run_guarded(func):
    """Returns ``func()``; raises StatsBusy or StatsTimeout (both 503)."""
    timeout = settings.STATS_TIMEOUT_MS
    deadline = time.monotonic() + timeout / 1000

    def check_deadline(execute, sql, params, many, context):
        if time.monotonic() > deadline:
            raise StatsTimeout
        return execute(sql, params, many, context)

    try:
        # settings and locks are bound to the transaction and end with it
        with transaction.atomic():
            with connection.cursor() as cursor:
                _acquire_slot(cursor)
                cursor.execute(
                    "SELECT set_config('statement_timeout', %s, true), "
                    "set_config('max_parallel_workers_per_gather', '0', true), "
                    "set_config('jit', 'off', true)",
                    [str(timeout)],
                )
            with connection.execute_wrapper(check_deadline):
                return func()
    except OperationalError as e:
        if isinstance(e.__cause__, QueryCanceled):
            raise StatsTimeout from e
        raise
