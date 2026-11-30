"""Summarise the backend's structured timing logs.
    docker compose logs backend --no-log-prefix > backend.log      (PowerShell: docker compose logs backend --no-log-prefix | Out-File -Encoding utf8 backend.log)
    python scripts/latency_report.py backend.log
Reads the JSON lines {"evt":"timing","stage":...} and prints count / median / p95 / max for every timed field of every stage."""
import json, statistics, sys
rows = {}
for line in open(sys.argv[1] if len(sys.argv) > 1 else "backend.log", encoding="utf-8", errors="ignore"):
    line = line.strip()
    if not line.startswith("{") or '"evt": "timing"' not in line: continue
    try: e = json.loads(line)
    except ValueError: continue
    for k, v in e.items():
        if (k.endswith("_ms") or k in ("rtf", "audio_s")) and isinstance(v, (int, float)): rows.setdefault((e["stage"], k), []).append(v)
print(f"{'stage':<18}{'field':<22}{'n':>4}{'median':>10}{'p95':>10}{'max':>10}")
for (stage, k), xs in sorted(rows.items()):
    xs.sort(); p95 = xs[min(len(xs) - 1, int(len(xs) * 0.95))]
    print(f"{stage:<18}{k:<22}{len(xs):>4}{statistics.median(xs):>10.1f}{p95:>10.1f}{xs[-1]:>10.1f}")
print("\nRead it as: client.reply_to_first_audio_ms = what the farmer waits after the text appears. tts.synth_ms for the FIRST chunk + chat.llm_total_ms are its parts.")
