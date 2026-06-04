"""Sell-side Auction House workflow."""
from __future__ import annotations
import logging
import time
from . import vision
from .vision import Screen

log = logging.getLogger("fh6.seller")


def _names(screens) -> str:
    return "{" + ", ".join(sorted(s.name for s in screens)) + "}"


class Seller:
    """Lists the most recently selected/won car using deterministic inputs.

    The first implementation deliberately requires sell-side screen
    templates. Price entry is deterministic, but listing the wrong car would
    be expensive, so this class verifies each major sell screen before
    continuing.
    """

    def __init__(self, io, cfg, clock=time.monotonic, sleeper=time.sleep,
                 on_status=None):
        self.io = io
        self.cfg = cfg
        self.clock = clock
        self.sleeper = sleeper
        self.on_status = on_status
        self._stop = False

    def request_stop(self) -> None:
        self._stop = True

    def _status(self, text: str) -> None:
        log.info("[status] %s", text)
        if self.on_status:
            self.on_status(text)

    def _poll_delay(self) -> None:
        lo, hi = self.cfg.poll_interval_ms
        self.sleeper((lo + hi) / 2000.0)

    def _guard_focus(self) -> None:
        if self.cfg.win32_api_input:
            return
        if self.io.focused():
            return
        self._status("Paused: FH6 not focused")
        while not self.io.focused():
            if self._stop:
                return
            self.sleeper(0.5)

    def _press(self, name: str, times: int = 1) -> None:
        self._guard_focus()
        if self._stop:
            return
        if times <= 0:
            return
        self.io.press(name, times)

    def wait_for(self, screens: set, timeout: float):
        """Poll until the current screen is in `screens`, or timeout."""
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            if self._stop:
                return None
            before = self.clock()
            self._guard_focus()
            if self._stop:
                return None
            deadline += self.clock() - before
            current = self.io.screen(targets=screens)
            if current in screens:
                log.info("wait_for %s -> %s", _names(screens), current.name)
                return current
            self._poll_delay()
        log.info("wait_for %s -> TIMEOUT after %.0fs", _names(screens),
                 timeout)
        return None

    def _await_settle(self, prev, timeout: float = 1.2):
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            if self._stop:
                return Screen.UNKNOWN
            self._poll_delay()
            s = self.io.screen()
            if s != Screen.UNKNOWN and s != prev:
                return s
        return Screen.UNKNOWN

    def _goto_landing(self) -> bool:
        s = self.io.screen()
        for _ in range(8):
            if self._stop:
                return False
            if s == Screen.AH_LANDING:
                return True
            if s == Screen.UNKNOWN:
                self.sleeper(0.3)
                s = self.io.screen()
                continue
            self._press("esc")
            s = self._await_settle(prev=s)
        return False

    def _recover(self) -> str:
        self._status("Recovering from sell flow")
        return "recover_failed" if not self._goto_landing() else "failed"

    def _missing_templates(self) -> tuple:
        return vision.missing_templates(
            self.io.templates, vision.SELL_REQUIRED_TEMPLATES)

    def _open_start_auction(self) -> None:
        self._status("Opening Start Auction")
        self._press("down", self.cfg.sell_menu_down_presses)
        self._press("enter")

    def _select_car(self) -> bool:
        self._status("Selecting car to sell")
        self._press("down", self.cfg.sell_car_down_presses)
        self._press("enter")
        return self.wait_for(
            {Screen.AUCTION_SETUP}, self.cfg.timeout_generic_s) is not None

    def _configure_listing(self) -> None:
        self._status("Setting sell buyout")
        self._press("down", self.cfg.sell_buyout_field_down_presses)
        self._press("right", self.cfg.sell_buyout_max_presses)
        self._press("left", self.cfg.sell_buyout_decrement_presses)
        self._press("down", self.cfg.sell_confirm_down_presses)

    def _submit_listing(self) -> str:
        self._status("Listing car")
        self._press("enter")
        seen = self.wait_for(
            {Screen.LISTING_CONFIRM, Screen.LISTING_PROGRESS,
             Screen.LISTING_SUCCESS, Screen.LISTING_FAILED},
            self.cfg.timeout_generic_s)
        if seen == Screen.LISTING_CONFIRM:
            self._press("enter")
            seen = self.wait_for(
                {Screen.LISTING_PROGRESS, Screen.LISTING_SUCCESS,
                 Screen.LISTING_FAILED},
                self.cfg.timeout_generic_s)
        if seen == Screen.LISTING_PROGRESS:
            seen = self.wait_for(
                {Screen.LISTING_SUCCESS, Screen.LISTING_FAILED},
                self.cfg.timeout_listing_s)
        if seen == Screen.LISTING_SUCCESS:
            self._press("enter")
            return "sold"
        if seen == Screen.LISTING_FAILED:
            self._press("enter")
            return "failed"
        return "recover_failed"

    def sell_latest(self) -> str:
        """List one car.

        Returns: sold | failed | templates_missing | recover_failed.
        """
        missing = self._missing_templates()
        if missing and self.cfg.sell_require_templates:
            log.warning("sell flow missing templates: %s", ", ".join(missing))
            self._status("Sell paused: missing templates")
            return "templates_missing"

        if not self._goto_landing():
            return "recover_failed"

        self._open_start_auction()
        seen = self.wait_for(
            {Screen.CAR_SELECT, Screen.AUCTION_SETUP},
            self.cfg.timeout_generic_s)
        if seen is None:
            return self._recover()
        if seen == Screen.CAR_SELECT and not self._select_car():
            return self._recover()

        self._configure_listing()
        outcome = self._submit_listing()
        if outcome == "recover_failed":
            return self._recover()
        self._goto_landing()
        return outcome
