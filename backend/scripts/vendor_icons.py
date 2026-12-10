"""Refresh the vendored outline SVGs from the pinned Tabler Icons release."""
from io import BytesIO
from pathlib import Path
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
        (DIRECTORY / name).write_bytes(contents)


if __name__ == "__main__":
    main()
