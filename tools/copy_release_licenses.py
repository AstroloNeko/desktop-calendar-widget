"""Copy upstream notices from installed release build inputs."""
from importlib import metadata
from pathlib import Path
from shutil import copyfile
import sys
from zipfile import ZipFile


def copy_distribution(dist, destination):
    found = False
    for entry in dist.files or ():
        path = Path(entry)
        if ".." in path.parts or path.is_absolute():
            continue
        if (path.parts[0].endswith(".dist-info") and "licenses" in path.parts
                or path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))):
            source = Path(dist.locate_file(entry))
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(source, target)
            found |= path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))
    if not found:
        raise RuntimeError(f"Missing license for {dist.name}")


def main(destination):
    root = Path(__file__).resolve().parents[1]
    browser_modules = root / "experiments/windows-shell/calendar/node_modules"
    for name in ("react", "react-dom", "scheduler", "tailwindcss"):
        target = destination / "renderer" / name
        target.mkdir(parents=True, exist_ok=True)
        copyfile(browser_modules / name / "LICENSE", target / "LICENSE")

    names = ("requests", "certifi", "charset-normalizer", "idna", "urllib3", "tzdata",
             "pyinstaller", "pyinstaller-hooks-contrib", "packaging", "setuptools")
    for name in names:
        copy_distribution(metadata.distribution(name), destination / "python")
    for dist in metadata.distributions(path=[str(root / "build/oi3/sdk")]):
        copy_distribution(dist, destination / "dcal")

    base = Path(sys.base_prefix)
    copyfile(base / "LICENSE.txt", destination / "python" / "CPython-LICENSE.txt")
    for name in ("tcl", "tk"):
        # CPython 3.14 ships the Tcl/Tk libraries as ZIPs, older versions unpacked.
        archives = list((base / "tcl").glob(f"lib{name}[0-9]*.zip"))
        if archives:
            archive, = archives
            with ZipFile(archive) as source:
                terms = source.read(f"{name}_library/license.terms")
        else:
            path, = (base / "tcl").glob(f"{name}[0-9]*/license.terms")
            terms = path.read_bytes()
        (destination / "python" / f"{name}-license.terms").write_bytes(terms)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
