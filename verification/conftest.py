import pytest

from urbanflood.lisflood import find_binary


@pytest.fixture(scope="session")
def engine():
    try:
        return find_binary()
    except FileNotFoundError as e:
        pytest.skip(str(e))
