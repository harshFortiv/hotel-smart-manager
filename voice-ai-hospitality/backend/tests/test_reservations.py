from datetime import date, timedelta
from types import SimpleNamespace
from app.services.reservation_service import available_rooms, BookingError

def test_invalid_dates_raise():
    class DB: pass
    try: available_rooms(DB(), 1, date(2026,1,2), date(2026,1,1))
    except BookingError as exc: assert "Check-out" in str(exc)
    else: assert False, "expected BookingError"
