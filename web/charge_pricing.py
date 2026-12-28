"""Gives a finished charge its type and its cost without waiting for a page to be opened.

The same three passes the pages run (main._ctx), on a timer. A price that comes from a Home Assistant sensor is
read from its history, which Home Assistant keeps for ten days by default: a charge nobody looked at for longer
could no longer be priced (#559)."""
import logging
import threading
import time

import db_reader

log = logging.getLogger("charge_pricing")

_lock = threading.Lock()
_bg_started = False


def sweep() -> int:
    """One pass; returns how many charges it typed or priced. The ones the sensor missed go first: they have
    waited longest, and a Home Assistant still silent is then not asked for the others."""
    return (db_reader.price_charges_the_sensor_missed() + db_reader.auto_confirm_home_charges()
            + db_reader.price_default_charges())


def start_background(interval_s: int = 300) -> None:
    """Start the timer. Idempotent."""
    global _bg_started
    with _lock:
        if _bg_started:
            return
        _bg_started = True

    def _loop():
        while True:
            try:
                n = sweep()
                if n:
                    log.info("charge pricing: %d charge(s) typed or priced", n)
            except Exception as e:  # noqa: BLE001 — a bad pass must never stop the next one
                log.debug("charge pricing skipped: %s", e)
            time.sleep(interval_s)

    threading.Thread(target=_loop, daemon=True).start()
