"""Download the speech models into ./models (about 2 GB). Safe to run again: finished files are kept."""
import os
import sys
import urllib.request
from pathlib import Path

# An update runs the new version of this file from another folder, for the models that are here already.
MODELS = Path(os.environ.get("VOXOMATA_MODELS") or Path(__file__).with_name("models"))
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


def whisper_for_cuda() -> None:
    print("download whisper large-v3-turbo (about 1.6 GB, skipped if present)")
    from faster_whisper import download_model
    download_model("turbo", output_dir=str(MODELS / "whisper-turbo"))


def whisper_for_mac() -> None:
    print("download whisper large-v3-turbo for Apple silicon (about 1.6 GB, skipped if present)")
    from huggingface_hub import snapshot_download
    snapshot_download("mlx-community/whisper-large-v3-turbo", revision="a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
                      allow_patterns=["config.json", "weights.safetensors"], local_dir=MODELS / "whisper-turbo-mlx")


WHISPER = {"win32": whisper_for_cuda, "darwin": whisper_for_mac}  # by sys.platform. voice/backends.py has the same folders


def main() -> None:
    if sys.platform not in WHISPER:
        sys.exit("Only Windows and macOS are supported.")
    if sys.platform == "darwin":
        import truststore
        truststore.inject_into_ssl()  # use the certificates of macOS, also those of a company network
    MODELS.mkdir(exist_ok=True)
    for name, (url, size) in FILES.items():
        fetch(name, url, size)
    WHISPER[sys.platform]()
    print("all models ready")


if __name__ == "__main__":
    main()
