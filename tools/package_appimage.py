"""Build a Linux AppImage and source/setup zip for the current architecture."""
import glob
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
ARCH = os.environ.get("ARCH") or (
    "arm64" if os.uname().machine in ("aarch64", "arm64") else "amd64"
)
VERSION = os.environ.get("RELEASE_VERSION", "dev").removeprefix("v")

KEEP = (
    "assets", "docs", "engine", "natives", "port", "titles", "tools",
    "LICENSE", "README.md", "recomplauncher.json", "setup.sh",
)


def run(args):
    print("+", " ".join(args), flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def copy_tree(source, dest):
    os.makedirs(dest, exist_ok=True)
    shutil.copytree(source, dest, dirs_exist_ok=True)


def stage():
    appdir = os.path.join(DIST, "AppDir")
    shutil.rmtree(appdir, ignore_errors=True)
    os.makedirs(os.path.join(appdir, "usr", "bin"), exist_ok=True)

    for name in KEEP:
        source = os.path.join(ROOT, name)
        if os.path.isdir(source):
            copy_tree(source, os.path.join(appdir, "usr", "share", "infamous-port", name))
        elif os.path.isfile(source):
            shutil.copy2(source, os.path.join(appdir, "usr", "share", "infamous-port", name))

    share = os.path.join(appdir, "usr", "share", "infamous-port")
    desktop = os.path.join(appdir, "infamous-port.desktop")
    with open(desktop, "w", encoding="utf-8") as f:
        f.write(
            "[Desktop Entry]\n"
            "Name=inFAMOUS\n"
            "Comment=inFAMOUS PC Port\n"
            "Exec=infamous-port\n"
            "Icon=infamous-port\n"
            "Type=Application\n"
            "Categories=Game;\n"
            "Terminal=false\n"
        )
    icon = os.path.join(ROOT, "docs", "social-preview.png")
    if os.path.isfile(icon):
        shutil.copy2(icon, os.path.join(appdir, "infamous-port.png"))
        os.makedirs(os.path.join(appdir, "usr", "share", "icons", "hicolor", "256x256", "apps"), exist_ok=True)
        shutil.copy2(icon, os.path.join(appdir, "usr", "share", "icons", "hicolor", "256x256", "apps", "infamous-port.png"))

    apprun = os.path.join(appdir, "AppRun")
    with open(apprun, "w", encoding="utf-8") as f:
        f.write(
            "#!/bin/bash\n"
            'SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
            'PORT="$SELF/usr/share/infamous-port"\n'
            'export PATH="$SELF/usr/bin:$PATH"\n'
            'exec bash "$PORT/setup.sh" "$@"\n'
        )
    os.chmod(apprun, 0o755)

    launcher = os.path.join(appdir, "usr", "bin", "infamous-port")
    native_launcher = os.path.join(DIST, "Play inFAMOUS")
    if os.path.isfile(native_launcher):
        shutil.copy2(native_launcher, launcher)
    else:
        shutil.copy2(apprun, launcher)
    os.chmod(launcher, 0o755)
    return appdir


def get_appimagetool(appdir):
    tool = os.path.join(DIST, "appimagetool.AppImage")
    suffix = "aarch64" if ARCH == "arm64" else "x86_64"
    url = f"https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-{suffix}.AppImage"
    print(f"Downloading appimagetool: {url}", flush=True)
    try:
        urllib.request.urlretrieve(url, tool)
    except OSError as e:
        raise RuntimeError(f"could not download appimagetool: {e}") from e
    os.chmod(tool, 0o755)
    return tool


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main():
    os.makedirs(DIST, exist_ok=True)
    appdir = stage()
    os.makedirs(os.path.join(appdir, "usr", "share", "infamous-port"), exist_ok=True)
    version_text = f"Release v{VERSION} (inFAMOUS-port-v{VERSION}-Linux-{ARCH}.AppImage)\nSamiEnazi/infamous-port\n"
    with open(os.path.join(appdir, "port-version.txt"), "w", encoding="utf-8") as f:
        f.write(version_text)
    with open(os.path.join(appdir, "usr", "share", "infamous-port", "port-version.txt"), "w", encoding="utf-8") as f:
        f.write(version_text)

    appimage = os.path.join(DIST, f"inFAMOUS-port-v{VERSION}-Linux-{ARCH}.AppImage")
    tool = get_appimagetool(appdir)
    env = dict(os.environ, ARCH="aarch64" if ARCH == "arm64" else "x86_64")
    subprocess.run([tool, "--appimage-extract-and-run", appdir, appimage], cwd=ROOT, env=env, check=True)
    os.chmod(appimage, 0o755)

    zip_path = os.path.join(DIST, f"inFAMOUS-port-v{VERSION}-Linux-{ARCH}.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(appdir, "port-version.txt"), "port-version.txt")
        for name in KEEP:
            path = os.path.join(ROOT, name)
            if os.path.isfile(path):
                z.write(path, name)
                continue
            for base, _, files in os.walk(path):
                for file_name in files:
                    file_path = os.path.join(base, file_name)
                    rel = os.path.relpath(file_path, ROOT)
                    z.write(file_path, rel)
        for name in ("Install inFAMOUS", "Play inFAMOUS"):
            path = os.path.join(DIST, name)
            if os.path.isfile(path):
                z.write(path, name)

    checks = os.path.join(DIST, "SHA256SUMS")
    lines = []
    for path in sorted(glob.glob(os.path.join(DIST, "*.AppImage")) + glob.glob(os.path.join(DIST, "*.zip"))):
        if os.path.basename(path).startswith("inFAMOUS-port"):
            lines.append(f"{sha256(path)}  {os.path.basename(path)}")
    with open(checks, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    shutil.copy2(checks, os.path.join(DIST, f"SHA256SUMS-{ARCH}"))


if __name__ == "__main__":
    main()
