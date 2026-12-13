"""Plays speech faster without changing its pitch or leaving sounds out (WSOLA)."""
import numpy as np

WINDOW = 0.030  # seconds; long enough for a low voice, short enough to keep consonants
SEARCH = 0.010


def faster(audio: np.ndarray, rate: int, factor: float) -> np.ndarray:
    """Overlap short windows, each taken from where it best continues the one before it."""
    size = int(rate * WINDOW) // 2 * 2
    half, reach = size // 2, int(rate * SEARCH)
    if factor <= 1.01 or len(audio) < 2 * size + 2 * reach:
        return audio
    fade = np.hanning(size + 1)[:size].astype(np.float32)
    padded = np.concatenate([np.zeros(reach, np.float32), audio, np.zeros(size + 2 * reach, np.float32)])
    steps = int(len(audio) / factor / half)
    out = np.zeros((steps + 1) * half, np.float32)
    at = reach
    for n in range(steps):
        if n:
            follow = padded[at + half:at + half + size]  # what came next in the original
            start = int(n * half * factor)
            area = padded[start:start + size + 2 * reach]
            if len(area) < size + 2 * reach or len(follow) < size:
                break
            match = np.correlate(area, follow, "valid")
            energy = np.convolve(area ** 2, np.ones(size, np.float32), "valid")
            at = start + int(np.argmax(match / np.sqrt(energy + 1e-6)))
        out[n * half:n * half + size] += padded[at:at + size] * fade
    return out
