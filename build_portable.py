"""Package the existing embedded Python and isolated pinned deps, not the game."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


def build(output, embedded):
    source = Path(__file__).resolve().parent
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    runtime = output / "python"
    runtime.mkdir()
    for path in Path(embedded).iterdir():
        if path.is_file() and (path.suffix.lower() in (".exe", ".dll", ".pyd", ".zip", ".txt")
                               or path.name.lower().startswith("license")):
            shutil.copy2(path, runtime / path.name)
    (runtime / "python310._pth").write_text("python310.zip\n.\n..\n../deps\n", encoding="ascii")
    site = Path(sys.prefix) / "Lib" / "site-packages"
    deps = output / "deps"
    deps.mkdir()
    for path in site.iterdir():
        if path.name.startswith(("pip", "setuptools", "pkg_resources", "_distutils")) or path.name in ("__pycache__", "distutils-precedence.pth"):
            continue
        if path.is_dir():
            shutil.copytree(path, deps / path.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(path, deps / path.name)
    for name in ("direct_probe.py", "start_probe.py", "check_probe.py", "README.txt", "requirements-lock.txt"):
        shutil.copy2(source / name, output / name)
    (output / "START.bat").write_bytes(
        b'@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\n"%~dp0python\\python.exe" "%~dp0start_probe.py"\r\npause\r\n')
    # Validate imports against this actual embedded runtime before offering the archive.
    subprocess.run([str(runtime / "python.exe"), "-c", "import aiortc; import direct_probe; print(aiortc.__version__)"],
                   cwd=output, check=True)
    for filename, mode in (("START_WITHOUT_VPN.bat", "no-vpn"), ("START_WITH_VPN.bat", "vpn")):
        (output / filename).write_bytes((
            '@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\n'
            '"%~dp0python\\python.exe" "%~dp0start_probe.py" --test-mode '+mode+'\r\npause\r\n').encode('ascii'))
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
