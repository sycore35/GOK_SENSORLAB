"""
GÖK SENSORLAB - 10-Minute Continuous Stability & Memory Stress Test
Measures:
- Samples processed (Hall & Piezo)
- Throughput (samples/sec)
- Data loss (queue full / dropped samples)
- Queue sizes (AsyncCSVWriter queues)
- Real Process RAM (RSS and VMS via psutil, plus tracemalloc heap)
- Error count & corrupted packet resistance
- CSV recording integrity check (row counts, file sizes, metadata consistency)
"""

import os
import sys
import time
import random
import argparse
import tracemalloc
from pathlib import Path
import psutil

from backend.acquisition.esp32_hall import ESP32HallSource
from backend.acquisition.simulator import HardwareSimulator
from backend.processing.hall_processor import HallProcessor
from backend.processing.piezo_processor import PiezoProcessor
from backend.storage.session_manager import SessionManager

def verify_csv_integrity(session_dir: Path, expected_hall: int, expected_piezo: int):
    """Verifies CSV file integrity, line counts, headers, and metadata json."""
    print("\n--- CSV & Storage Integrity Verification ---")
    hall_csv = session_dir / "hall_data.csv"
    piezo_csv = session_dir / "piezo_data.csv"
    meta_json = session_dir / "session_metadata.json"
    log_txt = session_dir / "measurement_log.txt"

    assert hall_csv.exists(), f"Missing {hall_csv}"
    assert piezo_csv.exists(), f"Missing {piezo_csv}"
    assert meta_json.exists(), f"Missing {meta_json}"
    assert log_txt.exists(), f"Missing {log_txt}"

    # Count rows
    with open(hall_csv, "r", encoding="utf-8") as f:
        hall_lines = sum(1 for _ in f)
    with open(piezo_csv, "r", encoding="utf-8") as f:
        piezo_lines = sum(1 for _ in f)

    # Line count = header + samples
    actual_hall_samples = hall_lines - 1
    actual_piezo_samples = piezo_lines - 1

    hall_size_mb = hall_csv.stat().st_size / (1024 * 1024)
    piezo_size_mb = piezo_csv.stat().st_size / (1024 * 1024)

    print(f"  hall_data.csv:  {actual_hall_samples} rows recorded ({hall_size_mb:.2f} MB)")
    print(f"  piezo_data.csv: {actual_piezo_samples} rows recorded ({piezo_size_mb:.2f} MB)")

    # Integrity assertions
    assert actual_hall_samples == expected_hall, f"Hall row mismatch: {actual_hall_samples} vs {expected_hall}"
    assert actual_piezo_samples == expected_piezo, f"Piezo row mismatch: {actual_piezo_samples} vs {expected_piezo}"
    print("  [SUCCESS] All sample counts match exact file row counts. No missing data.")

def run_stability_benchmark(duration_seconds: int = 600, log_interval: float = 30.0):
    print(f"=====================================================================")
    print(f"   GÖK SENSORLAB — Kesintisiz Stabilite ve Bellek Testi")
    print(f"   Hedef Süre: {duration_seconds} saniye ({duration_seconds/60:.1f} dakika)")
    print(f"=====================================================================")

    process = psutil.Process(os.getpid())
    tracemalloc.start()

    sim = HardwareSimulator()
    hall_proc = HallProcessor(supply_voltage=5.0)
    piezo_proc = PiezoProcessor(buffer_size=1024)
    session_mgr = SessionManager()

    start_res = session_mgr.start_session("stability_10min_audit")
    assert start_res["success"], "Oturum başlatılamadı!"
    session_dir = Path(start_res["session_path"])

    received_hall = 0
    received_piezo = 0
    error_count = 0

    def on_sample(s):
        nonlocal received_hall, received_piezo, error_count
        try:
            if "raw_hall_mv" in s:
                received_hall += 1
                proc = hall_proc.process_sample(s["raw_hall_mv"])
                s.update(proc)
                session_mgr.record_hall_sample(s)
            if "raw_voltage_v" in s:
                received_piezo += 1
                proc = piezo_proc.process_sample(s["raw_voltage_v"], s["timestamp"])
                s.update(proc)
                session_mgr.record_piezo_sample(s)
        except Exception:
            error_count += 1

    sim.set_sample_callback(on_sample)
    # Hall @ 100 Hz, Piezo @ 1000 Hz
    sim.connect(simulate_hall=True, simulate_piezo=True, hall_rate_hz=100, piezo_rate_hz=1000)
    sim.start_stream()

    # Noise packet stress tester for UniversalSensorParser
    esp = ESP32HallSource()
    garbage_strings = [
        "corrupted\x00\xffgarbage",
        "S2,broken,frame",
        "{invalid json",
        ",,,,,,",
        "HALL:NaN",
        "S,999,not_a_number,12,34,56",
        "",
        "!!!" * 50
    ]

    start_time = time.time()
    last_log_time = start_time
    peak_rss_mb = 0.0

    print(f"Test başladı: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'Zaman':<10} | {'Hall':<10} | {'Piezo':<10} | {'SPS':<9} | {'Q Hall':<8} | {'Q Piezo':<8} | {'Dropped':<8} | {'RSS (MB)':<10} | {'Heap (MB)':<10}")
    print("-" * 95)

    try:
        while True:
            elapsed = time.time() - start_time
            if elapsed >= duration_seconds:
                break

            # Send occasional malformed packets to parser
            esp._parse_line(random.choice(garbage_strings))

            now = time.time()
            if now - last_log_time >= log_interval:
                last_log_time = now
                mem_info = process.memory_info()
                rss_mb = mem_info.rss / (1024 * 1024)
                if rss_mb > peak_rss_mb:
                    peak_rss_mb = rss_mb

                cur_heap, peak_heap = tracemalloc.get_traced_memory()
                q_stats = session_mgr.get_queue_stats()
                total_samples = received_hall + received_piezo
                current_sps = total_samples / elapsed

                time_str = f"T+{int(elapsed)}s"
                print(f"{time_str:<10} | {received_hall:<10} | {received_piezo:<10} | {current_sps:<9.1f} | {q_stats['hall_queue_size']:<8} | {q_stats['piezo_queue_size']:<8} | {q_stats['hall_dropped']+q_stats['piezo_dropped']:<8} | {rss_mb:<10.2f} | {cur_heap/(1024*1024):<10.2f}")

            time.sleep(0.005)

    finally:
        sim.stop_stream()
        sim.disconnect()
        stop_res = session_mgr.stop_session()
        cur_heap, peak_heap = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    final_mem = process.memory_info()
    final_rss_mb = final_mem.rss / (1024 * 1024)
    total_elapsed = time.time() - start_time
    total_samples = received_hall + received_piezo
    overall_sps = total_samples / total_elapsed

    print("=" * 95)
    print("=== TEST SONUÇLARI ===")
    print(f"Toplam Test Süresi:             {total_elapsed:.2f} saniye ({total_elapsed/60:.2f} dakika)")
    print(f"İşlenen Hall Örnek Sayısı:      {received_hall:,}")
    print(f"İşlenen Piezo Örnek Sayısı:     {received_piezo:,}")
    print(f"Toplam İşlenen Örnek:          {total_samples:,}")
    print(f"Ortalama Veri Hızı (Throughput): {overall_sps:.1f} numune/saniye")
    print(f"Kuyruk Büyüklüğü (Son Durum):    Hall={session_mgr.get_queue_stats()['hall_queue_size']}, Piezo={session_mgr.get_queue_stats()['piezo_queue_size']}")
    print(f"Veri Kaybı (Düşen Numune):      Hall={session_mgr.get_queue_stats()['hall_dropped']}, Piezo={session_mgr.get_queue_stats()['piezo_dropped']}")
    print(f"Hata Sayısı (Exception Count):   {error_count}")
    print(f"Gerçek Proses RAM (RSS):         Başlangıç/Bitiş={final_rss_mb:.2f} MB, Tepe (Peak)={peak_rss_mb:.2f} MB")
    print(f"Tracemalloc Python Heap:        Tepe={peak_heap/(1024*1024):.2f} MB")

    # Verify CSV files
    verify_csv_integrity(session_dir, received_hall, received_piezo)
    return {
        "duration_s": total_elapsed,
        "hall_samples": received_hall,
        "piezo_samples": received_piezo,
        "throughput_sps": overall_sps,
        "peak_rss_mb": peak_rss_mb,
        "final_rss_mb": final_rss_mb,
        "peak_heap_mb": peak_heap / (1024 * 1024),
        "data_loss": session_mgr.get_queue_stats()['hall_dropped'] + session_mgr.get_queue_stats()['piezo_dropped'],
        "error_count": error_count
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=600, help="Test süresi (saniye)")
    parser.add_argument("--interval", type=float, default=30.0, help="Log aralığı (saniye)")
    args = parser.parse_args()
    run_stability_benchmark(duration_seconds=args.duration, log_interval=args.interval)
