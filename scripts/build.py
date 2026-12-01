#!/usr/bin/env python3
# Copyright 2025 The Oikome Authors
# SPDX-License-Identifier: Apache-2.0

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from manifest import package_files, validate_manifest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist"
DOWNLOAD = "https://github.com/oikome/oikome-plugins/releases/download/catalog"


def build_package(package: Path) -> dict:
    manifest = validate_manifest(package)
    files = package_files(package)
    name = f"{package.name}-{manifest['version']}.zip"
    target = OUT / name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            relative = path.relative_to(package)
            info = zipfile.ZipInfo(relative.as_posix(), (2025, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    data = target.read_bytes()
    return {
        "manifest": manifest,
        "download": f"{DOWNLOAD}/{name}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }


def packages():
    return sorted(package for package in (ROOT / "packages").iterdir() if package.is_dir())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate every package without writing dist files")
    args = parser.parse_args()
    if args.check:
        for package in packages():
            validate_manifest(package)
            package_files(package)
        print(f"Checked {len(packages())} official plugin packages")
        return
    OUT.mkdir(exist_ok=True)
    entries = [build_package(package) for package in packages()]
    categories = json.loads((ROOT / "categories.json").read_text())
    category_ids = {category["id"] for category in categories}
    assert len(category_ids) == len(categories)
    assert all("en" in category["names"] for category in categories)
    assert all(entry["manifest"].get("category") in category_ids for entry in entries)
    index = {"schemaVersion": 1, "categories": categories, "plugins": entries}
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n")
    print(f"Built {len(entries)} official plugin packages in {OUT}")


if __name__ == "__main__":
    main()
