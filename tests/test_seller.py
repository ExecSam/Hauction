from types import SimpleNamespace
import sys
import types
import unittest

sys.modules.setdefault("cv2", types.SimpleNamespace())
sys.modules.setdefault("numpy", types.SimpleNamespace())

from fh6_sniper import vision
from fh6_sniper.seller import Seller
from fh6_sniper.vision import Screen


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeIO:
    def __init__(self, templates):
        self.current = Screen.AH_LANDING
        self.templates = templates
        self.presses = []

    def focused(self):
        return True

    def screen(self, targets=None):
        return self.current

    def press(self, name, times=1):
        for _ in range(times):
            self.presses.append(name)
            self._advance(name)

    def _advance(self, name):
        if self.current == Screen.AH_LANDING and name == "enter":
            self.current = Screen.CAR_SELECT
        elif self.current == Screen.CAR_SELECT and name == "enter":
            self.current = Screen.AUCTION_SETUP
        elif self.current == Screen.AUCTION_SETUP and name == "enter":
            self.current = Screen.LISTING_CONFIRM
        elif self.current == Screen.LISTING_CONFIRM and name == "enter":
            self.current = Screen.LISTING_SUCCESS
        elif self.current == Screen.LISTING_SUCCESS and name == "enter":
            self.current = Screen.AH_LANDING


def cfg(**overrides):
    values = dict(
        poll_interval_ms=(1, 1),
        win32_api_input=False,
        timeout_generic_s=1.0,
        timeout_listing_s=1.0,
        sell_require_templates=True,
        sell_menu_down_presses=2,
        sell_car_down_presses=0,
        sell_buyout_field_down_presses=1,
        sell_buyout_max_presses=3,
        sell_buyout_decrement_presses=1,
        sell_confirm_down_presses=0,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class SellerTests(unittest.TestCase):
    def test_refuses_to_sell_when_templates_are_missing(self):
        clock = FakeClock()
        io = FakeIO(templates={})
        seller = Seller(io, cfg(), clock=clock, sleeper=clock.sleep)

        with self.assertLogs("fh6.seller", level="WARNING"):
            self.assertEqual(seller.sell_latest(), "templates_missing")
        self.assertEqual(io.presses, [])

    def test_lists_car_at_max_buyout_minus_configured_decrement(self):
        clock = FakeClock()
        templates = {name: object() for name in vision.SELL_REQUIRED_TEMPLATES}
        io = FakeIO(templates=templates)
        seller = Seller(io, cfg(), clock=clock, sleeper=clock.sleep)

        self.assertEqual(seller.sell_latest(), "sold")
        self.assertEqual(
            io.presses,
            [
                "down", "down", "enter",
                "enter",
                "down",
                "right", "right", "right",
                "left",
                "enter",
                "enter",
                "enter",
            ],
        )


if __name__ == "__main__":
    unittest.main()
