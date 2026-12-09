import unittest
from unittest.mock import Mock, patch

from src.core.event_bus import EventTypes
from src.monitors import idle_monitor
from src.monitors.idle_monitor import IdleMonitor


class IdleMonitorTests(unittest.TestCase):
    def test_elapsed_time_uses_unsigned_32_bit_ticks(self):
        monitor = IdleMonitor(Mock())
        with patch.object(idle_monitor.ctypes, "windll") as windows:
            windows.user32.GetLastInputInfo.return_value = True
            for last_input, current in [
                (0xFFFF_FF00, 0x0000_0100),  # Full counter rollover.
                (0x7FFF_FF00, -0x7FFF_FF00),  # ctypes returns 0x80000100 as signed.
            ]:
                with self.subTest(last_input=last_input, current=current):
                    monitor.last_input_info.dwTime = last_input
                    windows.kernel32.GetTickCount.return_value = current
                    self.assertEqual(monitor._get_idle_time_seconds(), 0.512)

    def test_idle_session_spans_rollover_and_ends_on_input(self):
        bus = Mock()
        monitor = IdleMonitor(bus, idle_threshold_seconds=60)
        monitor.monitor_started = 0
        with (patch.object(idle_monitor.ctypes, "windll") as windows,
              patch.object(idle_monitor.time, "monotonic", return_value=120),
              patch.object(idle_monitor.time, "time", side_effect=[1000, 1001, 1002])):
            windows.user32.GetLastInputInfo.return_value = True
            monitor.last_input_info.dwTime = (1 << 32) - 60_500
            # 500 ms before wrap, 500 ms after wrap, then fresh input.
            windows.kernel32.GetTickCount.side_effect = [-500, 500, 1500]
            monitor.poll()
            monitor.poll()
            bus.publish.assert_called_once_with(EventTypes.IDLE_STARTED, {"idle_threshold": 60})
            monitor.last_input_info.dwTime = 1500
            monitor.poll()
            self.assertEqual(bus.publish.call_count, 2)
            event, payload = bus.publish.call_args.args
            self.assertEqual(event, EventTypes.IDLE_ENDED)
            self.assertEqual(payload["idle_duration_seconds"], 62)
