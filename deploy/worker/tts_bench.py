"""How fast three videos get their voices on this machine, one video at a time or all at once (animation_agent/tts.py).

Each setting runs in its own process: three threads each speak one video's lines in the cast's two voices, the way
three video jobs do. Run on the worker, as the worker's user, from /opt/syllabyte-worker:

    runuser -u syllabyte-worker -- env HOME=/var/lib/syllabyte-worker .venv/bin/python deploy/worker/tts_bench.py

Prints, per setting, when each video's last line was ready and how many seconds of speech a second of work made.
No model calls, no network once Kokoro is cached. Takes a few minutes; run it while the worker is idle.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LINES = [
    "Okay so a random variable is just a number that comes out of a random experiment.",
    "Wait, so the mean is where the values balance, like a seesaw?",
    "Exactly, and the variance tells you how far they usually land from that balance point.",
    "So if the variance is small, the values stay close to the mean, right?",
    "Yep, and Chebyshev's inequality puts a number on how rarely they wander far away.",
    "Hold on, does that work for any distribution, or only the normal one?",
    "Any distribution with a finite variance, which is why it is so useful.",
    "Okay, then the law of large numbers says the sample mean settles down near the true mean.",
    "And the central limit theorem says the sample mean looks normal when n is large.",
    "So that is why we keep dividing by the square root of n in these formulas.",
]
SETTINGS = [  # (label, SYLLABYTE_TTS_PARALLEL, SYLLABYTE_TTS_THREADS)
    ("one video at a time (the default)", "off", ""),
    ("all at once, PyTorch default threads", "on", ""),
    ("all at once, 2 threads per line", "on", "2"),
    ("all at once, 1 thread per line", "on", "1"),
]


def run_one() -> None:
    """One setting, in this process: three videos' lines, then a JSON line with the timings."""
    from animation_agent import tts
    from syllabyte_common.cast import load_cast

    cast = load_cast()
    voices = [cast.explainer.voice, cast.peer.voice]
    tts.warm_voices(voices)
    backend = tts.KokoroBackend()
    done, speech = {}, {}
    start = time.monotonic()

    def video(n: int, out: Path) -> None:
        def speak_all() -> float:
            total = 0.0
            for j, line in enumerate(LINES):
                total += backend.synthesize_words(line, out / f"v{n}_{j}.wav", voice=voices[j % 2])[0]
            return total

        if tts.parallel_voices():
            speech[n] = speak_all()
        else:
            with tts._SYNTH_LOCK:  # what synthesize_segments holds for a whole video when voices aren't parallel
                speech[n] = speak_all()
        done[n] = time.monotonic() - start

    with tempfile.TemporaryDirectory() as tmp:
        threads = [threading.Thread(target=video, args=(n, Path(tmp))) for n in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    import torch

    print(json.dumps({"done": [round(done[n], 1) for n in range(3)], "speech": round(sum(speech.values()), 1),
                      "torch_threads": torch.get_num_threads()}))


def main() -> None:
    if "--one" in sys.argv:
        run_one()
        return
    print(f"{os.cpu_count()} cores; 3 videos x {len(LINES)} lines each\n")
    for label, parallel, threads in SETTINGS:
        env = {**os.environ, "SYLLABYTE_TTS_PARALLEL": parallel, "SYLLABYTE_TTS_THREADS": threads}
        out = subprocess.run([sys.executable, __file__, "--one"], env=env, capture_output=True, text=True)
        last = (out.stdout.strip().splitlines() or [""])[-1]
        try:
            r = json.loads(last)
        except json.JSONDecodeError:
            print(f"{label}: failed\n{out.stderr[-2000:]}")
            continue
        wall = max(r["done"])
        print(f"{label} (PyTorch threads {r['torch_threads']})")
        print(f"  videos' voices ready after {r['done'][0]} s, {r['done'][1]} s, {r['done'][2]} s; "
              f"{r['speech']} s of speech in {wall} s ({r['speech'] / wall:.1f} s of speech per second)\n")


if __name__ == "__main__":
    main()
