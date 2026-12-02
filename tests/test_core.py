"""Unit tests for DNet Meter core logic and taskbar docking calculations."""

import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from config_manager import ConfigManager, THEMES
from net_monitor import NetworkMonitor
from win32_taskbar import compute_horizontal_slot


class TestTaskbarSlotMath(unittest.TestCase):
    def test_reserves_space_at_rebar_right_edge(self):
        # Standard 1920px screen: ReBar runs x=320..1650, MSTask runs 320..1650
        widget_x, target_w = compute_horizontal_slot(
            rebar_left=320,
            rebar_right=1650,
            mstask_left=320,
            mstask_right=1650,
            widget_w=120,
            pad_left=6,
            pad_right=6,
            min_tasklist_px=140,
        )
        # Widget sits at right edge of ReBar minus right padding
        self.assertEqual(widget_x, 1650 - 120 - 6)
        # MSTask ends cleanly to the left of widget (minus left padding)
        self.assertEqual(320 + target_w, widget_x - 6)
        self.assertLess(320 + target_w, widget_x)

    def test_shifts_left_when_tray_expands(self):
        # TrayNotifyWnd grows leftward, shrinking ReBar right edge from 1650 to 1520
        x1, w1 = compute_horizontal_slot(320, 1650, 320, 1650, widget_w=120)
        x2, w2 = compute_horizontal_slot(320, 1520, 320, 1520, widget_w=120)
        self.assertEqual(x1 - x2, 130)
        self.assertEqual(w1 - w2, 130)

    def test_does_not_crush_narrow_tasklist(self):
        # ReBar is too narrow to shrink MSTask below min_tasklist_px
        widget_x, target_w = compute_horizontal_slot(
            rebar_left=100,
            rebar_right=320,
            mstask_left=100,
            mstask_right=320,
            widget_w=120,
            pad_left=6,
            pad_right=6,
            min_tasklist_px=140,
        )
        self.assertIsNone(target_w)
        self.assertGreaterEqual(widget_x, 104)


class TestNetworkMonitor(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.data_file = os.path.join(self._tmpdir.name, "usage.json")
        self.monitor = NetworkMonitor(data_file=self.data_file, history_length=10)

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_format_speed_bytes_and_bits(self):
        self.assertEqual(NetworkMonitor.format_speed(0, "bytes"), "0.0 KB/s")
        self.assertEqual(NetworkMonitor.format_speed(1024 * 50, "bytes"), "50.0 KB/s")
        self.assertEqual(NetworkMonitor.format_speed(1024 * 1024 * 2.5, "bytes"), "2.5 MB/s")
        self.assertEqual(NetworkMonitor.format_speed(1024 ** 3 * 1.2, "bytes"), "1.2 GB/s")

        self.assertEqual(NetworkMonitor.format_speed(0, "bits"), "0.0 kbps")
        self.assertEqual(NetworkMonitor.format_speed(125_000, "bits"), "1.0 Mbps")
        self.assertEqual(NetworkMonitor.format_speed(125_000_000, "bits"), "1.0 Gbps")

    def test_format_bytes(self):
        self.assertEqual(NetworkMonitor.format_bytes(512), "512 B")
        self.assertEqual(NetworkMonitor.format_bytes(2048), "2.0 KB")
        self.assertEqual(NetworkMonitor.format_bytes(5 * 1024 * 1024), "5.0 MB")
        self.assertEqual(NetworkMonitor.format_bytes(3 * 1024 ** 3), "3.00 GB")

    def test_update_tracks_speed_and_persists_usage(self):
        samples = [(1000, 500), (11_000, 3_500), (21_000, 6_500)]
        times = [100.0, 101.0, 102.0]

        with patch.object(self.monitor, "_read_counters", side_effect=samples), \
             patch("net_monitor.time.perf_counter", side_effect=times):
            self.monitor.update()  # baseline
            dl1, ul1 = self.monitor.update()
            dl2, ul2 = self.monitor.update()

        self.assertGreater(dl1, 0)
        self.assertGreater(ul1, 0)
        self.assertAlmostEqual(dl2, 0.8 * 10_000 + 0.2 * dl1, places=2)
        self.assertEqual(self.monitor.session_download, 20_000)
        self.assertEqual(self.monitor.session_upload, 6_000)

        today_dl, today_ul = self.monitor.get_today_usage()
        self.assertEqual((today_dl, today_ul), (20_000, 6_000))

        self.monitor.close()
        self.assertTrue(os.path.exists(self.data_file))
        reloaded = NetworkMonitor(data_file=self.data_file)
        self.assertEqual(reloaded.get_today_usage(), (20_000, 6_000))
        self.assertEqual(reloaded.get_all_time_usage(), (20_000, 6_000))

    def test_sleep_resume_does_not_spike_speed(self):
        # 60-second gap simulates laptop sleep/wake
        with patch.object(self.monitor, "_read_counters", side_effect=[(1000, 1000), (50_000_000, 50_000_000)]), \
             patch("net_monitor.time.perf_counter", side_effect=[10.0, 70.0]):
            self.monitor.update()
            dl, ul = self.monitor.update()

        self.assertEqual((dl, ul), (0.0, 0.0))
        self.assertEqual(self.monitor.session_download, 0)

    def test_reset_today_clears_today_and_session(self):
        with patch.object(self.monitor, "_read_counters", side_effect=[(0, 0), (5000, 2000)]), \
             patch("net_monitor.time.perf_counter", side_effect=[1.0, 2.0]):
            self.monitor.update()
            self.monitor.update()

        self.monitor.reset_today_usage()
        self.assertEqual(self.monitor.get_today_usage(), (0, 0))
        self.assertEqual(self.monitor.session_download, 0)
        self.assertEqual(self.monitor.peak_download, 0.0)

    def test_snapshot_average_uses_collected_sample_count(self):
        with patch.object(self.monitor, "_read_counters", side_effect=[(0, 0), (10_000, 2_000), (20_000, 4_000)]), \
             patch("net_monitor.time.perf_counter", side_effect=[1.0, 2.0, 3.0]):
            self.monitor.update()
            dl1, ul1 = self.monitor.update()
            dl2, ul2 = self.monitor.update()

        snap = self.monitor.get_snapshot()
        self.assertAlmostEqual(snap.avg_download, (dl1 + dl2) / 2.0, places=2)
        self.assertAlmostEqual(snap.avg_upload, (ul1 + ul2) / 2.0, places=2)

    def test_recent_daily_usage_returns_ordered_seven_day_window(self):
        today = datetime.date.today()
        two_days_ago = (today - datetime.timedelta(days=2)).isoformat()
        today_str = today.isoformat()
        self.monitor.usage_data["daily"][two_days_ago] = {"dl": 1234, "ul": 567}
        self.monitor.usage_data["daily"][today_str] = {"dl": 9000, "ul": 3000}

        recent = self.monitor.get_recent_daily_usage(7)
        self.assertEqual(len(recent), 7)
        self.assertEqual(recent[-1], (today_str, 9000, 3000))
        self.assertEqual(recent[-3], (two_days_ago, 1234, 567))
        self.assertEqual(recent[-2][1:], (0, 0))


class TestConfigManager(unittest.TestCase):
    def test_atomic_save_and_theme_lookup(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            mgr = ConfigManager(filepath=cfg_path, sync_registry=False)
            mgr.set("theme", "Midnight Blue")
            mgr.set("monthly_quota_gb", 250)

            with open(cfg_path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            self.assertEqual(raw["theme"], "Midnight Blue")
            self.assertEqual(raw["monthly_quota_gb"], 250)

            mgr2 = ConfigManager(filepath=cfg_path, sync_registry=False)
            self.assertEqual(mgr2.get_theme_colors(), THEMES["Midnight Blue"])
            self.assertEqual(mgr2.get("monthly_quota_gb"), 250)


if __name__ == "__main__":
    unittest.main()
