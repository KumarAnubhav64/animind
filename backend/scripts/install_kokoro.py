"""Install the pinned Kokoro assets used by AniMind's local voice provider."""

import argparse
from hashlib import file_digest
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import urlopen


RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
ASSETS = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def verify(path: Path, expected: str) -> bool:
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest() == expected


def install(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, checksum in ASSETS.items():
        destination = directory / name
        if destination.is_file() and verify(destination, checksum):
            print(f"Already verified {name}", flush=True)
            continue
        print(f"Downloading {name}", flush=True)
        with NamedTemporaryFile(dir=directory, delete=False) as target:
            temporary = Path(target.name)
        try:
            with urlopen(f"{RELEASE}/{name}", timeout=60) as source, temporary.open("wb") as target:
                shutil.copyfileobj(source, target)
            if not verify(temporary, checksum):
                raise ValueError(f"Checksum mismatch for {name}")
            temporary.chmod(0o644)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.home() / ".local/share/animind/kokoro")
    install(parser.parse_args().directory.expanduser())
