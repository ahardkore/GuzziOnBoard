"""Offline helper for the Node/Python log analyzer parity test (stdin/stdout JSON)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from guzzionboard.map_analysis import analyze_fuel_log

inputs = json.load(sys.stdin)
results = []
for body in inputs["bodies"]:
    names = (
        "x_channel", "y_channel", "measured_afr_channel", "target_afr_channel",
        "target_afr_constant", "target_afr_table", "min_samples", "max_correction_percent",
        "max_afr_stddev", "time_channel", "timestamp_unit", "wideband_delay_ms",
        "settle_time_ms", "max_time_gap_ms", "min_cell_duration_ms", "max_x_rate_per_s",
        "max_y_rate_per_s", "afr_unit", "stoich_afr", "binning_mode",
    )
    options = {name: body[name] for name in names if name in body}
    results.append(analyze_fuel_log(inputs["table"], body["rows"], **options))
json.dump(results, sys.stdout, allow_nan=False)
