#!/usr/bin/env python3
# Copyright 2025 The Oikome Authors
# SPDX-License-Identifier: Apache-2.0

"""Build the official plugin packages and the catalog files Oikome reads."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import zipfile

from manifest import package_files, require, string_at, valid_id, valid_language, validate_manifest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist"
REPOSITORY = "https://github.com/oikome/oikome-plugins"
DOWNLOAD = f"{REPOSITORY}/releases/download/catalog"
# A package's release notes, kept beside it but not shipped in its ZIP.
CHANGELOG = "CHANGELOG.md"
MAX_VERSIONS = 20
MAX_NOTES = 2000
MAX_REASON = 300
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
DESKTOP = {"macos": "stable", "windows": "stable", "linux": "stable"}


def version_key(version):
    match = VERSION.match(version)
    return tuple(int(part) for part in match.groups()) if match else None


def release_notes(package: Path, version: str) -> str:
    """The section of the package's CHANGELOG.md headed `## <version>`."""
    path = package / CHANGELOG
    if not path.is_file():
        return ""
    notes, inside = [], False
    for line in path.read_text().splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            inside = heading == version or heading.startswith(version + " ")
            continue
        if inside:
            notes.append(line)
    text = "\n".join(notes).strip()
    require(len(text) <= MAX_NOTES, f"{package.name}: the notes for {version} are longer than {MAX_NOTES} characters")
    return text


def shipped(package: Path):
    return [path for path in package_files(package) if path.relative_to(package).as_posix() != CHANGELOG]


def build_package(package: Path) -> tuple[dict, Path]:
    manifest = validate_manifest(package)
    name = f"{package.name}-{manifest['version']}.zip"
    target = OUT / name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in shipped(package):
            relative = path.relative_to(package)
            info = zipfile.ZipInfo(relative.as_posix(), (2025, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    data = target.read_bytes()
    entry = {
        "manifest": manifest,
        "download": f"{DOWNLOAD}/{name}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }
    return entry, target


def cards_of(manifest):
    cards = manifest.get("capabilities", {}).get("cards", [])
    if not cards and "reads" in manifest:
        cards = [{"id": "card", "reads": manifest["reads"]["what"]}]
    return cards


def kinds_of(manifest):
    capabilities = manifest.get("capabilities", {})
    kinds = [kind for kind in ("cards", "sources", "preview", "mcpClients") if capabilities.get(kind)]
    if "cards" not in kinds and "reads" in manifest:
        kinds.insert(0, "cards")
    return kinds


def slim(manifest, official):
    """What Browse and update checks need; the full manifest stays in the ZIP."""
    cards = cards_of(manifest)
    english = [card["reads"].strip() for card in cards]
    translations = {}
    for language, text in sorted(manifest.get("translations", {}).items()):
        own = {field: text[field].strip() for field in ("name", "description") if field in text}
        reads = []
        for index, card in enumerate(cards):
            card_text = text.get("cards", {}).get(card["id"], {})
            reads.append((card_text.get("reads") or (text.get("reads") if index == 0 else None) or card["reads"]).strip())
        if reads != english:
            own["reads"] = reads
        if own:
            translations[language] = own
    folder = "sources" if (ROOT / "sources" / manifest["id"]).is_dir() else "packages"
    entry = {
        "id": manifest["id"],
        "name": manifest["name"].strip(),
        "by": manifest["by"].strip(),
        "description": manifest.get("description", "").strip(),
        "tags": manifest.get("tags", []),
        "kinds": kinds_of(manifest),
        "reads": english,
        "official": official,
        "source": f"{REPOSITORY}/tree/main/{folder}/{manifest['id']}",
        "translations": translations,
    }
    if "category" in manifest:
        entry["category"] = manifest["category"]
    return entry


def version_entry(package, built, published_at):
    manifest = built["manifest"]
    return {
        "version": manifest["version"],
        "minAppVersion": manifest.get("minAppVersion", "0.0.0"),
        "manifestVersion": manifest.get("manifestVersion", 1),
        "platforms": manifest.get("platforms", DESKTOP),
        "domains": manifest.get("network", {}).get("domains", []),
        "notes": release_notes(package, manifest["version"]),
        "publishedAt": published_at,
        "download": built["download"],
        "sha256": built["sha256"],
        "bytes": built["bytes"],
    }


def read_json(path):
    if path is None or not Path(path).is_file():
        return None
    return json.loads(Path(path).read_text())


def check_reason(item, key):
    string_at(item.get("reason"), f"{key}.reason", MAX_REASON)
    translations = item.get("translations", {})
    require(type(translations) is dict and len(translations) <= 40, f"{key}.translations is invalid")
    for language, text in translations.items():
        require(valid_language(language), f"{key}.translations has an invalid language tag: {language}")
        string_at(text, f"{key}.translations.{language}", MAX_REASON)


def read_status(ids):
    """The hand-kept lists of deprecated, removed and blocked plugins."""
    status = json.loads((ROOT / "status.json").read_text())
    require(type(status) is dict and set(status) <= {"deprecated", "removed", "blocked"}, "status.json has unknown lists")
    for list_name, fields in (
        ("deprecated", {"id", "reason", "translations", "replacement"}),
        ("removed", {"id", "reason", "translations"}),
        ("blocked", {"id", "reason", "translations", "versions"}),
    ):
        items = status.setdefault(list_name, [])
        require(type(items) is list, f"status.json {list_name} must be a list")
        seen = set()
        for index, item in enumerate(items):
            key = f"status.json {list_name}[{index}]"
            require(type(item) is dict and set(item) <= fields, f"{key} has unknown fields")
            require(valid_id(item.get("id")), f"{key}.id is invalid")
            require(item["id"] not in seen, f"{key} repeats {item['id']}")
            seen.add(item["id"])
            check_reason(item, key)
            if list_name == "deprecated":
                require(item["id"] in ids, f"{key}: {item['id']} is not a package; a plugin no longer published is removed")
                if "replacement" in item:
                    require(item["replacement"] in ids and item["replacement"] != item["id"], f"{key}.replacement must be another package")
            if list_name == "removed":
                require(item["id"] not in ids, f"{key}: {item['id']} is still in packages/")
            if list_name == "blocked" and "versions" in item:
                versions = item["versions"]
                require(type(versions) is list and versions and all(type(v) is str and version_key(v) for v in versions), f"{key}.versions must list x.y.z versions")
    return status


def packages():
    return sorted(package for package in (ROOT / "packages").iterdir() if package.is_dir())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate every package without writing dist files")
    parser.add_argument("--previous", help="the catalog.json published last, to keep earlier versions and dates")
    parser.add_argument("--assets", help="`gh release view catalog --json assets`: what the release holds now")
    parser.add_argument("--now", help="the publication time to record (default: now, UTC)")
    args = parser.parse_args()
    ids = {package.name for package in packages()}
    for package in packages():
        manifest = validate_manifest(package)
        require(version_key(manifest["version"]), f"{package.name}: catalog versions are three numeric parts, such as 1.2.0")
        shipped(package)
        release_notes(package, manifest["version"])
    status = read_status(ids)
    if args.check:
        print(f"Checked {len(ids)} official plugin packages")
        return
    now = args.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    previous = read_json(args.previous) or {"schemaVersion": 2, "plugins": []}
    require(previous.get("schemaVersion") == 2, "the previous catalog is not schema version 2")
    earlier = {plugin["id"]: plugin for plugin in previous["plugins"]}
    # The release keeps every ZIP it was given; without its list (a local
    # build) every earlier version is taken to be there still.
    assets = read_json(args.assets)
    held = None if assets is None else {asset["name"]: asset for asset in assets["assets"]}
    removed = {item["id"] for item in status["removed"]}
    gone = set(earlier) - ids
    require(gone <= removed, f"plugins left the catalog without a reason in status.json removed: {', '.join(sorted(gone - removed))}")

    OUT.mkdir(exist_ok=True)
    built, plugins, upload = [], [], []
    for package in packages():
        entry, target = build_package(package)
        built.append(entry)
        version = entry["manifest"]["version"]
        before = earlier.get(package.name, {})
        versions = {item["version"]: item for item in before.get("versions", [])}
        same = versions.get(version)
        published_at = same["publishedAt"] if same and same["sha256"] == entry["sha256"] else now
        versions[version] = version_entry(package, entry, published_at)
        kept = [
            item
            for item in versions.values()
            if version_key(item["version"])
            and (held is None or item["version"] == version or f"{package.name}-{item['version']}.zip" in held)
        ]
        kept.sort(key=lambda item: version_key(item["version"]), reverse=True)
        kept = kept[:MAX_VERSIONS]
        plugin = slim(entry["manifest"], official=True)
        plugin["listedAt"] = before.get("listedAt", now)
        plugin["updatedAt"] = max(item["publishedAt"] for item in kept)
        plugin["versions"] = kept
        plugins.append(plugin)
        asset = (held or {}).get(target.name)
        if asset is None or asset.get("digest") != f"sha256:{entry['sha256']}":
            upload.append(target.name)

    categories = json.loads((ROOT / "categories.json").read_text())
    category_ids = {category["id"] for category in categories}
    assert len(category_ids) == len(categories)
    assert all("en" in category["names"] for category in categories)
    assert all(entry["manifest"].get("category") in category_ids for entry in built)

    def write(name, value, compact=False):
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":")) if compact else json.dumps(value, ensure_ascii=False, indent=2)
        (OUT / name).write_text(text + "\n")

    # Read by Oikome from before the catalog's second schema.
    write("index.json", {"schemaVersion": 1, "categories": categories, "plugins": built})
    # Compact: thousands of entries, each with every app language.
    write("catalog.json", {"schemaVersion": 2, "generatedAt": now, "categories": categories, "plugins": plugins}, compact=True)
    write("status.json", {"schemaVersion": 1, "generatedAt": now, **status})
    downloads = {}
    for name, asset in (held or {}).items():
        for plugin_id in ids | removed:
            rest = name[len(plugin_id) + 1:] if name.startswith(plugin_id + "-") else ""
            if rest.endswith(".zip") and version_key(rest[:-4]):
                downloads[plugin_id] = downloads.get(plugin_id, 0) + int(asset.get("downloadCount", 0))
    write("downloads.json", {"schemaVersion": 1, "generatedAt": now, "downloads": dict(sorted(downloads.items()))})
    # Uploading a ZIP again resets its download count: only new or changed
    # packages go up, with the catalog files.
    names = upload + ["index.json", "catalog.json", "status.json", "downloads.json"]
    (OUT / "upload.txt").write_text("".join(f"{name}\n" for name in names))
    print(f"Built {len(built)} official plugin packages in {OUT}; {len(upload)} to upload")


if __name__ == "__main__":
    main()
