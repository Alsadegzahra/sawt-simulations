"""The fake restaurant back end: availability rules and a bookings file.

No LiveKit code here, so the rules can be tested on their own.
Dates are "YYYY-MM-DD", times are 24-hour "HH:MM".
A time after midnight (00:00-00:59) counts as the late part of the evening of `date`.
"""

import json
import re
import uuid
from datetime import date, datetime, time
from pathlib import Path

import config


SAUDI_MOBILE = re.compile(r"05\d{8}")


def normalise_phone(phone: str) -> str:
    """Drop spaces, dashes, dots and brackets, and turn +966 5… into 05…:
    "055-123-4567" -> "0551234567", "+966 55 123 4567" -> "0551234567"."""
    phone = re.sub(r"[\s\-().]", "", phone)
    if phone.startswith("+9665"):
        phone = "0" + phone[4:]
    return phone


class BookingRefused(Exception):
    """The request breaks a restaurant rule. The message is safe to tell the caller."""


def _parse(date_str: str, time_str: str) -> tuple[date, time]:
    try:
        d = date.fromisoformat(date_str.strip())
    except ValueError:
        raise BookingRefused(f"'{date_str}' is not a valid date; use YYYY-MM-DD.")
    try:
        t = datetime.strptime(time_str.strip(), "%H:%M").time()
    except ValueError:
        raise BookingRefused(f"'{time_str}' is not a valid time; use 24-hour HH:MM.")
    return d, t


def _is_open(t: time) -> bool:
    # Open 13:00 to 01:00: valid start times are 13:00-23:59 and 00:00-00:59.
    return t >= config.OPENING_TIME or t < config.CLOSING_TIME


def _check_rules(d: date, t: time, people: int) -> None:
    if d < config.MOCK_TODAY:
        raise BookingRefused(f"{d.isoformat()} is in the past.")
    if not (config.MIN_PEOPLE <= people <= config.MAX_PEOPLE):
        raise BookingRefused(
            f"We take bookings for {config.MIN_PEOPLE} to {config.MAX_PEOPLE} people only."
        )
    if not _is_open(t):
        raise BookingRefused("We are open from 1 PM to 1 AM; that time is outside our hours.")


class Restaurant:
    def __init__(self, bookings_file: Path):
        self.bookings_file = bookings_file

    def _load(self) -> list[dict]:
        return json.loads(self.bookings_file.read_text())["bookings"]

    def _save(self, bookings: list[dict]) -> None:
        self.bookings_file.write_text(json.dumps({"bookings": bookings}, indent=2))

    def _slot_full(self, d: date, t: time) -> bool:
        if (d.weekday(), t.hour) in config.FULLY_BOOKED:
            return True
        taken = sum(
            1
            for b in self._load()
            if b["date"] == d.isoformat() and int(b["time"][:2]) == t.hour
        )
        return taken >= config.TABLES_PER_HOUR

    def _alternatives(self, d: date, t: time) -> list[str]:
        """Up to 3 open times on the same date, nearest first."""
        hours = list(range(13, 24)) + [0]
        free = [h for h in hours if h != t.hour and not self._slot_full(d, time(h, 0))]
        free.sort(key=lambda h: abs((h if h >= 13 else h + 24) - (t.hour if t.hour >= 13 else t.hour + 24)))
        return [f"{h:02d}:00" for h in free[:3]]

    def check_availability(self, date_str: str, time_str: str, people: int) -> dict:
        d, t = _parse(date_str, time_str)
        _check_rules(d, t, people)
        if self._slot_full(d, t):
            return {
                "available": False,
                "reason": "fully booked",
                "alternatives": self._alternatives(d, t),
            }
        return {"available": True}

    def create_booking(
        self, name: str, date_str: str, time_str: str, people: int, phone: str
    ) -> dict:
        d, t = _parse(date_str, time_str)
        _check_rules(d, t, people)
        if not name.strip():
            raise BookingRefused("A name is required.")
        phone = normalise_phone(phone)
        if not SAUDI_MOBILE.fullmatch(phone):
            raise BookingRefused(
                "A valid Saudi mobile number is required: 10 digits starting with 05."
            )
        if self._slot_full(d, t):
            raise BookingRefused("That time is fully booked.")
        booking = {
            "booking_id": uuid.uuid4().hex[:8].upper(),
            "name": name.strip(),
            "date": d.isoformat(),
            "time": t.strftime("%H:%M"),
            "people": people,
            "phone": phone.strip(),
        }
        self._save(self._load() + [booking])
        return booking
