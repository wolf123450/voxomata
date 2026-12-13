import numpy as np

from voice.stretch import faster

RATE = 24000


def test_it_is_shorter_at_the_same_pitch_and_loudness():
    tone = 0.5 * np.sin(2 * np.pi * 200 * np.arange(RATE * 2) / RATE).astype(np.float32)
    for factor in (1.3, 1.5, 1.8):
        out = faster(tone, RATE, factor)
        assert abs(len(out) / len(tone) - 1 / factor) < 0.03
        middle = out[2000:-2000]
        peak = np.argmax(np.abs(np.fft.rfft(middle))) * RATE / len(middle)
        assert abs(peak - 200) < 3
        assert abs(np.sqrt(np.mean(middle ** 2)) - 0.5 / np.sqrt(2)) < 0.03


def test_normal_speed_and_tiny_sounds_are_left_alone():
    sound = np.ones(100, np.float32)
    assert faster(sound, RATE, 1.8) is sound
    sound = np.zeros(RATE, np.float32)
    assert faster(sound, RATE, 1.0) is sound
