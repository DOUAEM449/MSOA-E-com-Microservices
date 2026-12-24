import asyncio

import saga
from database import get_connection, initialize_database


class FakeInventory:
    def __init__(self):
        self.down = True
        self.released = []

    async def release(self, items, order_id=""):
        if self.down:
            raise RuntimeError("inventory down")
        self.released.append(order_id)


def test_compensation_is_retried_until_it_succeeds(tmp_path):
    path = tmp_path / "orders.db"
    initialize_database(path)
    inventory = FakeInventory()
    saga.start(path, "o1", [{"productId": 1, "quantity": 2}])

    assert asyncio.run(saga.compensate(path, inventory, "o1")) is False
    inventory.down = False
    asyncio.run(saga.recover(path, inventory, min_age_seconds=0))
    asyncio.run(saga.recover(path, inventory, min_age_seconds=0))

    assert inventory.released == ["o1"]
    with get_connection(path) as connection:
        state = connection.execute("SELECT state FROM order_sagas").fetchone()[0]
    assert state == "COMPENSATED"
