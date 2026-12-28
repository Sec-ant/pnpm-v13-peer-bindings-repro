#!/usr/bin/env python3
"""Compare v13 lockfile writes at 4096 and 4097 expanded peer bindings."""

import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


def pack(root, name, version, peers):
    data = json.dumps({
        "name": name, "version": version, "peerDependencies": dict.fromkeys(peers, "*"),
    }).encode()
    info = tarfile.TarInfo("package/package.json")
    info.size = len(data)
    with tarfile.open(root / f"{name}-{version}.tgz", "w:gz") as archive:
        archive.addfile(info, io.BytesIO(data))


def workspace(project, packages):
    project.mkdir()
    (project / "package.json").write_text('{"name":"root","private":true}')
    for major in (1, 2):
        host = project / f"host-{major}"
        host.mkdir()
        deps = {name: f"file:../../{name}-1.0.0.tgz" for name in packages}
        deps["base"] = f"file:../../base-{major}.0.0.tgz"
        (host / "package.json").write_text(json.dumps({
            "name": host.name, "version": "1.0.0", "dependencies": deps,
        }))


def reproduce(pnpm, root, env, version, top_peers):
    print(f"top peers: {', '.join(top_peers)}")
    for major in (1, 2):
        pack(root, "base", f"{major}.0.0", [])
    # Each level peers on the base and all earlier levels. The same lower
    # levels recur in multiple branches of the expanded reference.
    levels = []
    for index in range(12):
        name = f"p{index:02}"
        pack(root, name, "1.0.0", ["base", *levels])
        levels.append(name)
    pack(root, "top", "1.0.0", top_peers)

    def install(project, fmt, label):
        (project / "pnpm-workspace.yaml").write_text(
            f"packages: ['host-*']\nlockfile:\n  format: {fmt}\n"
        )
        cmd = [pnpm, "install", "--lockfile-only", "--offline", "--ignore-scripts",
               "--no-frozen-lockfile", "--store-dir", str(project / "store")]
        result = subprocess.run(cmd, cwd=project, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(f"{label} exit code: {result.returncode}")
        if result.returncode:
            print(result.stdout.strip())
            if fmt == "v9" or "a peer reference expands to more than 4096 bindings" not in result.stdout:
                result.check_returncode()

    if version.startswith("12."):
        migration = root / "migration"
        workspace(migration, [*levels, "top"])
        install(migration, "v9", "fresh v9")
        install(migration, "v13", "v9 -> v13")
    fresh = root / "fresh"
    workspace(fresh, [*levels, "top"])
    install(fresh, "v13", "fresh v13")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pnpm", nargs="?", default="pnpm")
    executable = shutil.which(parser.parse_args().pnpm)
    if not executable:
        parser.error("pnpm executable not found")
    pnpm = os.path.abspath(executable)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = dict(PATH=os.environ["PATH"], HOME=tmp, TMPDIR=tmp,
                   XDG_CACHE_HOME=str(root / "cache"), XDG_DATA_HOME=str(root / "data"),
                   XDG_CONFIG_HOME=str(root / "config"))
        version = subprocess.check_output([pnpm, "--version"], cwd=root, env=env, text=True).strip()
        print("pnpm", version)
        for top_peers in (["p11"], ["p11", "base"]):
            case = root / "-".join(top_peers)
            case.mkdir()
            reproduce(pnpm, case, env, version, top_peers)
