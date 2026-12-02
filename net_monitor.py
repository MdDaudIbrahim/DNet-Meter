"""Real-time bandwidth sampler and persistent traffic usage tracker."""

from collections import deque
from dataclasses import dataclass
import datetime
import json
import os
import threading
import time

import psutil

from paths import get_data_dir

DEFAULT_DATA_FILE = os.path.join(get_data_dir(), "data_usage.json")

# Ignore intervals longer than this (typically system sleep/resume) so we don't
# compute bogus spikes or skew the rolling average.
MAX_VALID_SAMPLE_DT = 5.0


@dataclass(frozen=True)
class TrafficSnapshot:
    download_speed: float
    upload_speed: float
    avg_download: float
    avg_upload: float
    peak_download: float
    peak_upload: float
    session_download: int
    session_upload: int
    download_history: tuple[float, ...]
    upload_history: tuple[float, ...]


class NetworkMonitor:
    def __init__(self, data_file: str | None = None, history_length: int = 60):
        self.data_file = data_file or DEFAULT_DATA_FILE
        self.history_length = history_length
        self.selected_adapter = "all"

        self.download_speed = 0.0
        self.upload_speed = 0.0
        self.peak_download = 0.0
        self.peak_upload = 0.0

        self.download_history: deque[float] = deque([0.0] * history_length, maxlen=history_length)
        self.upload_history: deque[float] = deque([0.0] * history_length, maxlen=history_length)
        self._samples_collected = 0

        self._prev_counters: tuple[int, int] | None = None
        self._prev_time: float | None = None

        self.session_download = 0
        self.session_upload = 0

        self.lock = threading.RLock()
        self.usage_data = self._load_usage_data()
        self._save_counter = 0

    def get_adapters(self) -> list[str]:
        """Return usable network adapter names, excluding loopback interfaces."""
        adapters = ["All Networks"]
        try:
            counters = psutil.net_io_counters(pernic=True)
            stats = psutil.net_if_stats()
            active = []
            inactive = []
            for name in counters:
                if "loopback" in name.lower():
                    continue
                stat = stats.get(name)
                if stat and stat.isup:
                    active.append(name)
                else:
                    inactive.append(name)
            adapters.extend(sorted(active))
            adapters.extend(sorted(inactive))
        except Exception:
            pass
        return adapters

    def set_adapter(self, adapter_name: str) -> None:
        with self.lock:
            if not adapter_name or adapter_name == "All Networks":
                self.selected_adapter = "all"
            else:
                self.selected_adapter = adapter_name
            self._prev_counters = None
            self._prev_time = None
            self.download_speed = 0.0
            self.upload_speed = 0.0
            self.download_history = deque([0.0] * self.history_length, maxlen=self.history_length)
            self.upload_history = deque([0.0] * self.history_length, maxlen=self.history_length)
            self._samples_collected = 0

    def _read_counters(self, adapter: str) -> tuple[int, int]:
        try:
            if adapter == "all":
                c = psutil.net_io_counters(pernic=False)
                return (c.bytes_recv, c.bytes_sent) if c else (0, 0)

            pernic = psutil.net_io_counters(pernic=True)
            if adapter in pernic:
                c = pernic[adapter]
                return c.bytes_recv, c.bytes_sent

            c = psutil.net_io_counters(pernic=False)
            return (c.bytes_recv, c.bytes_sent) if c else (0, 0)
        except Exception:
            return 0, 0

    def update(self) -> tuple[float, float]:
        """Sample OS network counters and update speeds, history, and usage totals."""
        with self.lock:
            adapter = self.selected_adapter

        now = time.perf_counter()
        raw_recv, raw_sent = self._read_counters(adapter)

        flush_needed = False
        with self.lock:
            # Adapter changed while we were reading OS counters; discard this sample.
            if adapter != self.selected_adapter:
                return self.download_speed, self.upload_speed

            if self._prev_counters is None or self._prev_time is None:
                self._prev_counters = (raw_recv, raw_sent)
                self._prev_time = now
                return self.download_speed, self.upload_speed

            dt = now - self._prev_time
            if dt <= 0.05:
                return self.download_speed, self.upload_speed

            if dt > MAX_VALID_SAMPLE_DT:
                # System likely slept; reset baseline without fabricating a spike.
                self._prev_counters = (raw_recv, raw_sent)
                self._prev_time = now
                self.download_speed = 0.0
                self.upload_speed = 0.0
                return 0.0, 0.0

            prev_recv, prev_sent = self._prev_counters
            delta_recv = max(0, raw_recv - prev_recv)
            delta_sent = max(0, raw_sent - prev_sent)

            inst_dl = delta_recv / dt
            inst_ul = delta_sent / dt

            # Light exponential smoothing so brief jitter doesn't flicker the readout.
            alpha = 0.8
            self.download_speed = alpha * inst_dl + (1.0 - alpha) * self.download_speed
            self.upload_speed = alpha * inst_ul + (1.0 - alpha) * self.upload_speed

            if self.download_speed > self.peak_download:
                self.peak_download = self.download_speed
            if self.upload_speed > self.peak_upload:
                self.peak_upload = self.upload_speed

            self.download_history.append(self.download_speed)
            self.upload_history.append(self.upload_speed)
            if self._samples_collected < self.history_length:
                self._samples_collected += 1

            self.session_download += delta_recv
            self.session_upload += delta_sent
            self._record_traffic(delta_recv, delta_sent)

            self._prev_counters = (raw_recv, raw_sent)
            self._prev_time = now

            self._save_counter += 1
            if self._save_counter >= 5:
                self._save_counter = 0
                flush_needed = True

            speeds = (self.download_speed, self.upload_speed)

        if flush_needed:
            self._save_usage_data()

        return speeds

    def get_snapshot(self) -> TrafficSnapshot:
        """Return an immutable thread-safe snapshot for GUI painting."""
        with self.lock:
            dl_hist = tuple(self.download_history)
            ul_hist = tuple(self.upload_history)
            n = self._samples_collected
            if n > 0:
                avg_dl = sum(dl_hist[-n:]) / n
                avg_ul = sum(ul_hist[-n:]) / n
            else:
                avg_dl = 0.0
                avg_ul = 0.0
            return TrafficSnapshot(
                download_speed=self.download_speed,
                upload_speed=self.upload_speed,
                avg_download=avg_dl,
                avg_upload=avg_ul,
                peak_download=self.peak_download,
                peak_upload=self.peak_upload,
                session_download=self.session_download,
                session_upload=self.session_upload,
                download_history=dl_hist,
                upload_history=ul_hist,
            )

    def _load_usage_data(self) -> dict:
        default = {
            "daily": {},
            "monthly": {},
            "all_time": {"dl": 0, "ul": 0},
        }
        if not os.path.exists(self.data_file):
            return default
        try:
            with open(self.data_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                default["daily"] = data.get("daily", {}) if isinstance(data.get("daily"), dict) else {}
                default["monthly"] = data.get("monthly", {}) if isinstance(data.get("monthly"), dict) else {}
                all_time = data.get("all_time", {})
                if isinstance(all_time, dict):
                    default["all_time"] = {
                        "dl": int(all_time.get("dl", 0)),
                        "ul": int(all_time.get("ul", 0)),
                    }
        except (OSError, json.JSONDecodeError, ValueError):
            pass
        return default

    def _record_traffic(self, delta_recv: int, delta_sent: int) -> None:
        if delta_recv <= 0 and delta_sent <= 0:
            return

        today_str = datetime.date.today().isoformat()
        month_str = today_str[:7]

        with self.lock:
            day_entry = self.usage_data["daily"].setdefault(today_str, {"dl": 0, "ul": 0})
            day_entry["dl"] += delta_recv
            day_entry["ul"] += delta_sent

            month_entry = self.usage_data["monthly"].setdefault(month_str, {"dl": 0, "ul": 0})
            month_entry["dl"] += delta_recv
            month_entry["ul"] += delta_sent

            self.usage_data["all_time"]["dl"] += delta_recv
            self.usage_data["all_time"]["ul"] += delta_sent

    def _save_usage_data(self) -> None:
        with self.lock:
            payload = json.dumps(self.usage_data, indent=2)

        parent = os.path.dirname(self.data_file)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{self.data_file}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp_path, self.data_file)
        except OSError:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def get_today_usage(self) -> tuple[int, int]:
        today_str = datetime.date.today().isoformat()
        with self.lock:
            entry = self.usage_data["daily"].get(today_str, {"dl": 0, "ul": 0})
            return entry["dl"], entry["ul"]

    def get_yesterday_usage(self) -> tuple[int, int]:
        yesterday_str = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        with self.lock:
            entry = self.usage_data["daily"].get(yesterday_str, {"dl": 0, "ul": 0})
            return entry["dl"], entry["ul"]

    def get_month_usage(self) -> tuple[int, int]:
        month_str = datetime.date.today().isoformat()[:7]
        with self.lock:
            entry = self.usage_data["monthly"].get(month_str, {"dl": 0, "ul": 0})
            return entry["dl"], entry["ul"]

    def get_all_time_usage(self) -> tuple[int, int]:
        with self.lock:
            entry = self.usage_data.get("all_time", {"dl": 0, "ul": 0})
            return entry["dl"], entry["ul"]

    def get_recent_daily_usage(self, days: int = 7) -> list[tuple[str, int, int]]:
        """Return (iso_date, dl_bytes, ul_bytes) for the last N calendar days, oldest first."""
        days = max(1, int(days))
        today = datetime.date.today()
        result: list[tuple[str, int, int]] = []
        with self.lock:
            daily = self.usage_data.get("daily", {})
            for offset in range(days - 1, -1, -1):
                day_str = (today - datetime.timedelta(days=offset)).isoformat()
                entry = daily.get(day_str, {})
                result.append((day_str, int(entry.get("dl", 0)), int(entry.get("ul", 0))))
        return result

    def get_traffic_summary(self) -> dict[str, dict[str, int]]:
        t_dl, t_ul = self.get_today_usage()
        y_dl, y_ul = self.get_yesterday_usage()
        m_dl, m_ul = self.get_month_usage()
        a_dl, a_ul = self.get_all_time_usage()
        return {
            "Today": {"dl": t_dl, "ul": t_ul},
            "Yesterday": {"dl": y_dl, "ul": y_ul},
            "This Month": {"dl": m_dl, "ul": m_ul},
            "All-Time": {"dl": a_dl, "ul": a_ul},
        }

    def reset_today_usage(self) -> None:
        today_str = datetime.date.today().isoformat()
        with self.lock:
            self.usage_data["daily"][today_str] = {"dl": 0, "ul": 0}
            self.session_download = 0
            self.session_upload = 0
            self.peak_download = 0.0
            self.peak_upload = 0.0
        self._save_usage_data()

    def close(self) -> None:
        self._save_usage_data()

    @staticmethod
    def format_speed(bytes_per_sec: float, unit_mode: str = "bytes") -> str:
        """Format a byte/sec rate into KB/s, MB/s, GB/s or kbps, Mbps, Gbps."""
        rate = max(0.0, float(bytes_per_sec))
        if unit_mode == "bits":
            bits = rate * 8.0
            if bits >= 1_000_000_000:
                return f"{bits / 1_000_000_000:.1f} Gbps"
            if bits >= 1_000_000:
                return f"{bits / 1_000_000:.1f} Mbps"
            if bits >= 100:
                return f"{bits / 1_000:.1f} kbps"
            return "0.0 kbps"

        if rate >= 1_073_741_824:
            return f"{rate / 1_073_741_824:.1f} GB/s"
        if rate >= 1_048_576:
            return f"{rate / 1_048_576:.1f} MB/s"
        if rate >= 100:
            return f"{rate / 1024:.1f} KB/s"
        return "0.0 KB/s"

    @staticmethod
    def format_bytes(total_bytes: float) -> str:
        """Format a cumulative byte total into B, KB, MB, GB, or TB."""
        size = max(0.0, float(total_bytes))
        if size >= 1_099_511_627_776:
            return f"{size / 1_099_511_627_776:.2f} TB"
        if size >= 1_073_741_824:
            return f"{size / 1_073_741_824:.2f} GB"
        if size >= 1_048_576:
            return f"{size / 1_048_576:.1f} MB"
        if size >= 1024:
            return f"{size / 1024:.1f} KB"
        return f"{int(size)} B"
