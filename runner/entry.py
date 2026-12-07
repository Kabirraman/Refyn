"""Copy bounded fixture inputs into container scratch and emit the fixed probe receipt."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    if sys.argv[1:] not in (["3.10"], ["3.12"]):
        raise SystemExit(2)
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        root = Path(directory)
        for name in ("source", "generated"):
            shutil.copytree(Path("/input") / name, root / name)
        (root / "pytest.ini").write_text("[pytest]\n", encoding="ascii")
        subprocess.run(
            [sys.executable, "-I", "/opt/_fixture_probe.py", *sys.argv[1:]],
            cwd=root,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        receipt = root / "receipt.json"
        if receipt.stat().st_size > 2_000_000:
            raise SystemExit(3)
        sys.stdout.write(receipt.read_text(encoding="utf8"))


if __name__ == "__main__":
    main()
