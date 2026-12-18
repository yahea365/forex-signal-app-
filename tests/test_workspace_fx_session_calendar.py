import importlib.util
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT=Path(__file__).resolve().parents[1]/"scripts"/"workspace_fx_session_calendar.py"
SPEC=importlib.util.spec_from_file_location("fx_session_calendar",SCRIPT)
MODULE=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(MODULE)
NY=ZoneInfo("America/New_York")

def stamp(value):
    return int(value.timestamp()*1000)

class WeeklyFxSessionCalendarTests(unittest.TestCase):
    def test_friday_close_boundary(self):
        self.assertFalse(MODULE.is_weekly_fx_closed(stamp(datetime(2026,12,18,16,45,tzinfo=NY))))
        self.assertTrue(MODULE.is_weekly_fx_closed(stamp(datetime(2026,12,18,17,0,tzinfo=NY))))

    def test_saturday_is_closed(self):
        self.assertTrue(MODULE.is_weekly_fx_closed(stamp(datetime(2026,12,19,12,0,tzinfo=NY))))

    def test_sunday_open_boundary(self):
        self.assertTrue(MODULE.is_weekly_fx_closed(stamp(datetime(2026,12,20,16,45,tzinfo=NY))))
        self.assertFalse(MODULE.is_weekly_fx_closed(stamp(datetime(2026,12,20,17,0,tzinfo=NY))))

    def test_dst_transition_uses_new_york_wall_clock(self):
        # Before and after US spring DST change, 17:00 New York remains the boundary.
        self.assertTrue(MODULE.is_weekly_fx_closed(stamp(datetime(2026,3,8,16,45,tzinfo=NY))))
        self.assertFalse(MODULE.is_weekly_fx_closed(stamp(datetime(2026,3,8,17,0,tzinfo=NY))))
        self.assertTrue(MODULE.is_weekly_fx_closed(stamp(datetime(2026,11,1,16,45,tzinfo=NY))))
        self.assertFalse(MODULE.is_weekly_fx_closed(stamp(datetime(2026,11,1,17,0,tzinfo=NY))))

    def test_invalid_timestamp_rejected(self):
        for value in (0,-1,1.5,"123"):
            with self.assertRaises(ValueError):
                MODULE.is_weekly_fx_closed(value)

if __name__=="__main__":
    unittest.main()
