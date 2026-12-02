"""Build an isolated probe from the project's existing runtime and Steam DLL."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import zipfile


def build(output, embedded):
    source = Path(__file__).resolve().parent
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    runtime = output / "python"
    runtime.mkdir()
    for path in Path(embedded).iterdir():
        if path.is_file() and (path.suffix.lower() in (".exe", ".dll", ".pyd", ".zip", ".txt")):
            shutil.copy2(path, runtime / path.name)
    (runtime / "python310._pth").write_text("python310.zip\n.\n..\n", encoding="ascii")
    jar = source.parents[1] / "steam/libs/steamworks4j-1.10.0-SNAPSHOT.jar"
    with zipfile.ZipFile(jar) as z:
        (output / "steam_api64.dll").write_bytes(z.read("steam_api64.dll"))
    for name in ("steam_transport.py", "probe.py", "README.txt"):
        shutil.copy2(source / name, output / name)
    (output / "START.bat").write_bytes(
        b'@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\n"%~dp0python\\python.exe" "%~dp0probe.py"\r\necho.\r\npause\r\n')
    subprocess.run([str(runtime / "python.exe"), "-c",
                    "import probe, steam_transport; assert steam_transport.C.sizeof(steam_transport.Identity)==136; print('PORTABLE_IMPORT_PASS')"],
                   cwd=output, check=True)
    shutil.copy2(source.parents[1] / "LICENSE", output / "LICENSE")
    archive = output.with_suffix(".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in output.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                z.write(path, str(Path(output.name) / path.relative_to(output)))
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(checksum + "  " + archive.name + "\n", encoding="ascii")
    print(archive, archive.stat().st_size, checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--embedded", required=True)
    args = parser.parse_args()
    build(args.output, args.embedded)
