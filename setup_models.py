"""Download the speech models into ./models (about 2 GB). Safe to run again: finished files are kept."""
import sys
import urllib.request
from pathlib import Path

MODELS = Path(__file__).with_name("models")
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
FILES = {  # name -> (url, exact size in bytes)
    "silero_vad.onnx": (
        "https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx", 2204103),
    "smart-turn-v3.2-cpu.onnx": (
        "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-cpu.onnx", 8679182),
    "kokoro-v1.0.onnx": (KOKORO + "kokoro-v1.0.onnx", 325505369),
    "voices-v1.0.bin": (KOKORO + "voices-v1.0.bin", 28214398),
}


def fetch(name: str, url: str, size: int) -> None:
    target = MODELS / name
    if target.exists() and target.stat().st_size == size:
        print(f"ok       {name}")
        return
    print(f"download {name} ({size / 1e6:.0f} MB)")
    part = target.with_suffix(target.suffix + ".part")
    urllib.request.urlretrieve(url, part)
    got = part.stat().st_size
    if got != size:
        part.unlink()
        sys.exit(f"{name}: expected {size} bytes, got {got}. The published file may have changed.")
    part.replace(target)


def main() -> None:
    MODELS.mkdir(exist_ok=True)
    for name, (url, size) in FILES.items():
        fetch(name, url, size)
    print("download whisper large-v3-turbo (about 1.6 GB, skipped if present)")
    from faster_whisper import download_model
    download_model("turbo", output_dir=str(MODELS / "whisper-turbo"))
    print("all models ready")


if __name__ == "__main__":
    main()
