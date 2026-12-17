"""One audio file per run. Never publish partial output as a complete transcript."""
import hashlib
import json
import subprocess
import time
from pathlib import Path

RATE = 16000
MODEL = Path("/models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17")


def resources():
    root = Path("/sys/fs/cgroup")
    result = {}
    for name in ("memory.peak", "cpu.stat", "cpu.max", "memory.max"):
        path = root / name
        if path.is_file():
            result[name] = path.read_text().strip()
    return result


def process(pipe, out, recording, vad, window, convert, recognize):
    total = count = 0

    def drain():
        nonlocal count
        while not vad.empty():
            segment = vad.front
            start, samples = segment.start, segment.samples
            end = min(total, start + len(samples))
            if 0 <= start < end:
                text = recognize(samples[:end - start])
                count += 1
                row = dict(recording_id=recording, segment_id=f"S{count:05d}",
                           start_ms=start * 1000 // RATE,
                           end_ms=(end * 1000 + RATE - 1) // RATE,
                           timestamp_type="vad_segment", text=text)
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            vad.pop()

    while True:
        raw = pipe.read(window * 2)
        if not raw:
            break
        if len(raw) % 2:
            raise ValueError("Incomplete PCM sample")
        total += len(raw) // 2
        vad.accept_waveform(convert(raw.ljust(window * 2, b"\0")))
        drain()
    if not total:
        raise ValueError("Empty decoded audio")
    vad.flush()
    drain()
    return total / RATE, count


def main():
    started = time.monotonic()
    import numpy as np
    import sherpa_onnx as so

    audio = Path("/audio")
    with audio.open("rb") as source:
        recording = hashlib.file_digest(source, "sha256").hexdigest()

    config = so.VadModelConfig()
    config.sample_rate = RATE
    cfg = config.silero_vad
    cfg.model = "/models/silero_vad.onnx"
    cfg.min_silence_duration = 0.5
    cfg.min_speech_duration = 0.25
    cfg.max_speech_duration = 20
    vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=60)
    asr = so.OfflineRecognizer.from_sense_voice(
        model=str(MODEL / "model.int8.onnx"), tokens=str(MODEL / "tokens.txt"),
        language="auto", use_itn=False, num_threads=2, provider="cpu")

    def recognize(samples):
        stream = asr.create_stream()
        stream.accept_waveform(RATE, samples)
        asr.decode_stream(stream)
        return stream.result.text.strip()

    def convert(raw):
        return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0

    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
               "-protocol_whitelist", "file,pipe", "-i", str(audio), "-map", "0:a:0",
               "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    partial = Path("/output/transcript.jsonl.partial")
    with partial.open("x", encoding="utf-8") as out:
        with subprocess.Popen(command, stdout=subprocess.PIPE) as decoder:
            duration, count = process(decoder.stdout, out, recording, vad,
                                      cfg.window_size, convert, recognize)
            if decoder.wait():
                raise RuntimeError("FFmpeg decoding failed")
    elapsed = time.monotonic() - started
    metrics = dict(recording_id=recording, audio_seconds=duration, segments=count,
                   process_seconds=elapsed, process_rtf=elapsed / duration,
                   cgroup_snapshot=resources())
    with Path("/output/metrics.json").open("x") as out:
        json.dump(metrics, out, indent=2)
    partial.rename("/output/transcript.jsonl")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
