"""Synthetic e-commerce event generator.

A single background thread produces small batches of events and writes them to
SQLite. It is completely separate from the dashboard, so refreshing the
dashboard never creates events or changes the generation rate.

The dashboard talks to the generator only through the small public API:
start(), stop(), start_burst(), update_settings() and snapshot().
"""

import random
import threading
import time
import uuid
from datetime import datetime, timedelta

from faker import Faker

import config
import database


class EventGenerator:
    def __init__(self):
        self._fake = Faker("en_IN")  # Indian names; emails are synthetic (example.com style)
        self._lock = threading.Lock()
        self._stop_thread = threading.Event()
        self.started_at = time.time()

        # ---- settings (changed from the dashboard) ----
        self._running = False
        self._interval = config.DEFAULT_GEN_INTERVAL
        self._batch_size = config.DEFAULT_BATCH_SIZE
        self._burst_until = 0.0          # time.monotonic() value when burst ends
        self._burst_intensity = 1

        # ---- statistics (shown on the System Status tab) ----
        self._last_event_time = None
        self._last_write_time = None
        self._last_error = None
        self._total_generated = 0
        self._total_written = 0
        self._duplicates_ignored = 0

        # ---- synthetic data pools ----
        self._users = self._build_users()
        # Random popularity so some products sell more than others
        self._product_weights = [random.randint(1, 10) for _ in config.PRODUCTS]
        self._city_weights = [city[2] for city in config.CITIES]
        self._recent_purchases = []      # used to create realistic returns

        self._thread = threading.Thread(
            target=self._run, name="pulsestream-generator", daemon=True
        )
        self._thread.start()

    # ------------------------------------------------------------------
    # Public control API
    # ------------------------------------------------------------------
    def start(self):
        with self._lock:
            self._running = True

    def stop(self):
        with self._lock:
            self._running = False
            self._burst_until = 0.0      # a stopped generator cannot be bursting

    def update_settings(self, interval, batch_size):
        with self._lock:
            self._interval = float(interval)
            self._batch_size = int(batch_size)

    def start_burst(self, intensity, duration_seconds):
        """Multiply the batch size by `intensity` for `duration_seconds`."""
        with self._lock:
            self._burst_intensity = int(intensity)
            self._burst_until = time.monotonic() + float(duration_seconds)

    def snapshot(self):
        """Thread-safe copy of the current state for the UI."""
        with self._lock:
            remaining = max(0.0, self._burst_until - time.monotonic())
            return {
                "running": self._running,
                "bursting": self._running and remaining > 0,
                "burst_remaining": remaining,
                "burst_intensity": self._burst_intensity,
                "interval": self._interval,
                "batch_size": self._batch_size,
                "last_event_time": self._last_event_time,
                "last_write_time": self._last_write_time,
                "last_error": self._last_error,
                "total_generated": self._total_generated,
                "total_written": self._total_written,
                "duplicates_ignored": self._duplicates_ignored,
                "thread_alive": self._thread.is_alive(),
                "started_at": self.started_at,
            }

    # ------------------------------------------------------------------
    # Background loop
    # ------------------------------------------------------------------
    def _run(self):
        while not self._stop_thread.is_set():
            with self._lock:
                running = self._running
                interval = self._interval
                batch_size = self._batch_size
                bursting = time.monotonic() < self._burst_until
                intensity = self._burst_intensity if bursting else 1  # auto-return to normal

            if not running:
                self._stop_thread.wait(0.25)
                continue

            try:
                events = self._make_batch(batch_size * intensity, interval)
                self._store(events)
            except Exception as exc:  # keep the thread alive no matter what
                with self._lock:
                    self._last_error = f"Generator error: {exc}"

            self._stop_thread.wait(interval)

    def _store(self, events):
        with self._lock:
            self._total_generated += len(events)
            self._last_event_time = datetime.now()
        try:
            inserted = database.insert_events(events)
        except Exception as exc:  # sqlite3.Error etc.
            with self._lock:
                self._last_error = f"Database write failed: {exc}"
            return
        with self._lock:
            self._last_write_time = datetime.now()
            self._total_written += inserted
            self._duplicates_ignored += len(events) - inserted
            self._last_error = None

    # ------------------------------------------------------------------
    # Event creation
    # ------------------------------------------------------------------
    def _build_users(self):
        users = []
        for number in range(1, config.USER_POOL_SIZE + 1):
            gender = random.choice(["Male", "Female"])
            first = self._fake.first_name_male() if gender == "Male" else self._fake.first_name_female()
            users.append(
                {
                    "user_id": f"U{number:04d}",
                    "user_name": f"{first} {self._fake.last_name()}",
                    "gender": gender,
                    "email": self._fake.safe_email(),  # always a fake, non-routable domain
                }
            )
        return users

    @staticmethod
    def _time_fields(ts):
        return {
            "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
            "ts_epoch": int(ts.timestamp()),
            "event_date": ts.strftime("%Y-%m-%d"),
        }

    @staticmethod
    def _new_event_id():
        # uuid4 makes duplicates practically impossible; the DB UNIQUE constraint is a safety net
        return "evt_" + uuid.uuid4().hex

    def _make_batch(self, count, spread_seconds):
        """Create `count` events with timestamps spread over the last few seconds."""
        now = datetime.now()
        spread = max(0.0, min(spread_seconds, 5.0))
        events, seen_ids = [], set()

        for _ in range(count):
            ts = now - timedelta(seconds=random.uniform(0, spread))
            event_type = random.choices(config.EVENT_TYPES, weights=config.EVENT_WEIGHTS)[0]

            event = None
            if event_type == "return":
                event = self._make_return(ts)
                if event is None:            # nothing to return yet -> just a product view
                    event_type = "view"
            if event is None:
                event = self._make_standard_event(event_type, ts)

            while event["event_id"] in seen_ids:   # extra guard inside the batch
                event["event_id"] = self._new_event_id()
            seen_ids.add(event["event_id"])
            events.append(event)

        return events

    def _make_standard_event(self, event_type, ts):
        user = random.choice(self._users)
        product_id, product_name, category, price = random.choices(
            config.PRODUCTS, weights=self._product_weights
        )[0]
        city, state, _ = random.choices(config.CITIES, weights=self._city_weights)[0]
        device = random.choices(config.DEVICES, weights=config.DEVICE_WEIGHTS)[0]

        is_purchase = event_type == "purchase"
        quantity = random.choices([1, 2, 3], weights=[75, 18, 7])[0] if is_purchase else 1

        event = {
            "event_id": self._new_event_id(),
            **self._time_fields(ts),
            "event_type": event_type,
            **user,
            "product_id": product_id,
            "product_name": product_name,
            "category": category,
            "device": device,
            "city": city,
            "state": state,
            "price": float(price),
            "quantity": quantity,
            "amount": float(price * quantity) if is_purchase else 0.0,
            "order_id": ("ORD-" + uuid.uuid4().hex[:10].upper()) if is_purchase else None,
        }
        if is_purchase:
            self._recent_purchases.append(event)
            if len(self._recent_purchases) > 300:
                del self._recent_purchases[0]
        return event

    def _make_return(self, ts):
        """A return refers to an earlier purchase (same order, user and product)."""
        if not self._recent_purchases:
            return None
        original = self._recent_purchases.pop(random.randrange(len(self._recent_purchases)))
        event = dict(original)
        event.update(self._time_fields(ts))
        event["event_id"] = self._new_event_id()
        event["event_type"] = "return"
        return event
