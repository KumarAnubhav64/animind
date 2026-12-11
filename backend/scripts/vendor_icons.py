"""Refresh the vendored outline SVGs from the pinned Tabler Icons release."""
from io import BytesIO
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

VERSION = "3.56.0"
DIRECTORY = Path(__file__).resolve().parents[1] / "assets" / "icons"
ICONS = dict.fromkeys("""
mailbox server database laptop phone cloud globe router lock key user users building
house truck car sun leaf plant tree droplet flame bolt battery plug magnet atom flask
microscope dna virus shield heart brain clock scale
""".split())
ICONS.update(envelope="mail", factory="building-factory-2", boat="sailboat",
             plane="plane", gear="settings", laptop="device-laptop", house="home")


_BOUNDING_BOX = re.compile(rb'\s*<path stroke="none" d="M0 0h24v24H0z" fill="none"\s*/>')


def strip_bounding_box(svg: bytes) -> bytes:
    """Tabler icons start with an invisible 24x24 path; Manim draws it as a
    square frame once the icon gets a stroke, so remove it."""
    return _BOUNDING_BOX.sub(b"", svg)


def main() -> None:
    url = f"https://registry.npmjs.org/@tabler/icons/-/icons-{VERSION}.tgz"
    with urlopen(url, timeout=60) as response:
        archive = response.read()
    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as package:
        files = {
            f"{name}.svg": package.extractfile(f"package/icons/outline/{source or name}.svg").read()
            for name, source in ICONS.items()
        }
        files["LICENSE-tabler.txt"] = package.extractfile("package/LICENSE").read()
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for name, contents in files.items():
        (DIRECTORY / name).write_bytes(strip_bounding_box(contents))


if __name__ == "__main__":
    main()
