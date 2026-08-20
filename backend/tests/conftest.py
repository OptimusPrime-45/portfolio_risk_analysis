"""
Pytest configuration.

DELIBERATELY MINIMAL - no database fixtures, no async client, no event loop
policy. The API test suite is NOT revived here (see TICKET-5): the tests that
matter for the goal layer are pure-engine ones that need no Postgres, and
standing up a full integration harness under the current deadline would cost
more than it protects.

`pytest.ini` already sets `pythonpath = .` and `testpaths = tests`, so imports
resolve without help. Sync unit tests therefore run with no fixtures at all.

WHEN THE API TESTS ARE REVIVED (a follow-up ticket), this is where the async
engine, session-per-test transaction rollback and httpx AsyncClient fixtures
belong. Note that `pytest.ini` sets `asyncio_mode = auto` but `pytest-asyncio`
is not installed - that warning is pre-existing and will need resolving first.
"""
