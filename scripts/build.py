#!/usr/bin/env python3
# Copyright 2025 The Oikome Authors
# SPDX-License-Identifier: Apache-2.0

"""Build Oikome's and the community's plugins from their source, and the
catalog files Oikome reads.

    build.py --check                     build and check every plugin
    build.py --check --base origin/main  also check what a pull request changes
    build.py --try community/<id>        build one plugin to try in Oikome
    build.py --previous … --assets …     build the catalog to publish
"""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

from manifest import package_files, require, safe_path, string_at, valid_id, valid_language, validate_manifest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist"
TARGET = ROOT / "target"
COMPONENTIZE = ROOT / "tools" / "componentize"
REPOSITORY = "https://github.com/oikome/oikome-plugins"
DOWNLOAD = f"{REPOSITORY}/releases/download/catalog"
# Where a plugin is kept says who publishes it.
FOLDERS = {"official": True, "community": False}
# Beside each community plugin: the GitHub logins of its authors, who alone
# open its pull requests (per-folder OWNERS files, as Chromium and
# Kubernetes keep them; CODEOWNERS needs write access to the repository).
OWNERS = "OWNERS"
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
MANIFEST = "oikome-plugin.json"
# A plugin's release notes, kept beside it but not shipped in its ZIP.
CHANGELOG = "CHANGELOG.md"
# Beside a plugin and never in its package: its notes, licence and authors.
NOT_SHIPPED = {CHANGELOG, "README.md", "LICENSE", "LICENSE.md", "LICENSE.txt", OWNERS}
# What a plugin written in Rust is built from.
RUST_SOURCE = {"Cargo.toml", "Cargo.lock", "build.rs", "src", "wit", "tests", "target"}
WASM_TARGET = "wasm32-unknown-unknown"
# The licences a community plugin may have, permissive like Oikome's own,
# known by words their standard texts have. BSD-3-Clause before BSD-2-Clause.
LICENSES = (
    ("Apache-2.0", ("apache license", "version 2.0")),
    ("MIT", ("permission is hereby granted, free of charge",)),
    ("BSD-3-Clause", ("redistribution and use in source and binary forms", "neither the name")),
    ("BSD-2-Clause", ("redistribution and use in source and binary forms",)),
    ("ISC", ("permission to use, copy, modify, and/or distribute this software for any purpose",)),
    ("Zlib", ("provided 'as-is'", "permission is granted to anyone to use this software for any purpose")),
)
MAX_VERSIONS = 20
MAX_NOTES = 2000
MAX_REASON = 300
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
DESKTOP = {"macos": "stable", "windows": "stable", "linux": "stable"}


@dataclass(frozen=True)
class Plugin:
    folder: Path

    @property
    def id(self):
        return self.folder.name

    @property
    def place(self):
        return self.folder.parent.name

    @property
    def official(self):
        return FOLDERS[self.place]

    def __str__(self):
        return f"{self.place}/{self.id}"


def plugins():
    found = []
    for place in FOLDERS:
        if (ROOT / place).is_dir():
            found += [Plugin(path) for path in (ROOT / place).iterdir() if path.is_dir()]
    for plugin in found:
        require(valid_id(plugin.id), f"{plugin}: a plugin's folder is named by its id")
        require((plugin.folder / MANIFEST).is_file(), f"{plugin}: {MANIFEST} is missing")
    ids = [plugin.id for plugin in found]
    twice = sorted({id for id in ids if ids.count(id) > 1})
    require(not twice, f"a plugin id is taken twice: {', '.join(twice)}")
    return sorted(found, key=lambda plugin: plugin.id)


def source_manifest(plugin):
    return json.loads((plugin.folder / MANIFEST).read_text())


def version_key(version):
    match = VERSION.match(version) if type(version) is str else None
    return tuple(int(part) for part in match.groups()) if match else None


def release_notes(folder: Path, version: str) -> str:
    """The section of the plugin's CHANGELOG.md headed `## <version>`."""
    path = folder / CHANGELOG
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
    require(len(text) <= MAX_NOTES, f"{folder.name}: the notes for {version} are longer than {MAX_NOTES} characters")
    return text


def licence_file(plugin):
    files = [plugin.folder / name for name in ("LICENSE", "LICENSE.md", "LICENSE.txt") if (plugin.folder / name).is_file()]
    require(files, f"{plugin}: put the plugin's licence in a LICENSE file in its folder")
    return files[0]


def licence_of(plugin):
    """A community plugin's licence, from the LICENSE file in its folder."""
    text = " ".join(licence_file(plugin).read_text(errors="replace").lower().replace("’", "'").split())
    for licence, words in LICENSES:
        if all(word in text for word in words):
            return licence
    names = ", ".join(licence for licence, _ in LICENSES)
    require(False, f"{plugin}: its LICENSE must be one of {names}")


def owners_in(text):
    """The GitHub logins an OWNERS file lists: one a line, `#` starts a comment."""
    logins = set()
    for line in (text or "").splitlines():
        login = line.split("#", 1)[0].strip().removeprefix("@")
        if login:
            require(LOGIN.fullmatch(login), f"{OWNERS} lists GitHub logins, one a line")
            logins.add(login.lower())
    return logins


def run(command, cwd, plugin):
    command = [str(part) for part in command]
    try:
        subprocess.run(command, cwd=cwd, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError(f"{plugin}: `{' '.join(command)}` failed: {error}") from error


_componentize = None


def componentize():
    """The tool that makes a WebAssembly module the component Oikome runs."""
    global _componentize
    if _componentize is None:
        run(["cargo", "build", "--release", "--locked", "--manifest-path", COMPONENTIZE / "Cargo.toml", "--target-dir", TARGET / "tools"], ROOT, "tools/componentize")
        _componentize = TARGET / "tools" / "release" / "componentize"
    return _componentize


def build_kind(plugin):
    rust = (plugin.folder / "Cargo.toml").is_file()
    npm = (plugin.folder / "package.json").is_file()
    require(not (rust and npm), f"{plugin}: a plugin is built from Rust or with npm, not both")
    if rust:
        require((plugin.folder / "Cargo.lock").is_file(), f"{plugin}: commit its Cargo.lock, so it builds from the same dependencies")
        return "rust"
    if npm:
        require((plugin.folder / "package-lock.json").is_file(), f"{plugin}: commit its package-lock.json, so it builds from the same dependencies")
        return "npm"
    return "files"


def build_rust(plugin):
    """Its crate's one cdylib, built for WebAssembly from its locked dependencies."""
    try:
        metadata = subprocess.run(
            ["cargo", "metadata", "--no-deps", "--format-version", "1"],
            cwd=plugin.folder, check=True, capture_output=True, text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError(f"{plugin}: cargo could not read its Cargo.toml: {error}") from error
    packages = json.loads(metadata)["packages"]
    require(len(packages) == 1, f"{plugin}: its folder is one crate")
    libraries = [target for target in packages[0]["targets"] if "cdylib" in target["crate_types"]]
    require(len(libraries) == 1, f"{plugin}: its crate builds one cdylib library")
    target = TARGET / "plugins"
    run(["cargo", "build", "--release", "--locked", "--target", WASM_TARGET, "--target-dir", target], plugin.folder, plugin)
    module = target / WASM_TARGET / "release" / f"{libraries[0]['name'].replace('-', '_')}.wasm"
    require(module.is_file(), f"{plugin}: cargo built no {module.name}")
    return module


def copy(source: Path, target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def stage(plugin, into: Path) -> Path:
    """Build the plugin from its source into `into/<id>`: the files its package ships."""
    out = into / plugin.id
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    kind = build_kind(plugin)
    if kind == "npm":
        run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"], plugin.folder, plugin)
        run(["npm", "run", "build"], plugin.folder, plugin)
        built = plugin.folder / "dist"
        require(built.is_dir(), f"{plugin}: `npm run build` writes the plugin's files to dist/")
        copy(plugin.folder / MANIFEST, out / MANIFEST)
        for path in sorted(built.rglob("*")):
            if path.is_file() and not path.is_symlink():
                require(path.suffix.lower() != ".wasm", f"{plugin}: WebAssembly is built from Rust source, not shipped from npm")
                copy(path, out / path.relative_to(built))
    else:
        skip = NOT_SHIPPED | (RUST_SOURCE if kind == "rust" else set())
        for path in sorted(plugin.folder.rglob("*")):
            relative = path.relative_to(plugin.folder)
            if not path.is_file() or relative.parts[0] in skip:
                continue
            require(not path.is_symlink(), f"{plugin}: {relative} is a link")
            require(path.suffix.lower() != ".wasm", f"{plugin}: {relative} is built; WebAssembly is built here from its Rust source")
            copy(path, out / relative)
    if kind == "rust":
        manifest = source_manifest(plugin)
        capabilities = manifest.get("capabilities", {}) if type(manifest.get("capabilities")) is dict else {}
        entries = sorted({
            item["entry"]
            for name in ("sources", "preview")
            for item in capabilities.get(name, []) if type(capabilities.get(name)) is list
            if type(item) is dict and type(item.get("entry")) is str
        })
        require(len(entries) == 1, f"{plugin}: a plugin built from Rust has one WebAssembly entry")
        require(safe_path(entries[0]) and entries[0].endswith(".wasm"), f"{plugin}: its WebAssembly entry is not an allowed file name")
        module = build_rust(plugin)
        (out / entries[0]).parent.mkdir(parents=True, exist_ok=True)
        run([componentize(), module, out / entries[0]], ROOT, plugin)
    if not plugin.official:
        # The licences ask that copies carry their text. Oikome's own
        # plugins are under the repository's licence.
        require(not (out / "LICENSE.txt").exists(), f"{plugin}: LICENSE.txt is where its licence goes in the package")
        copy(licence_file(plugin), out / "LICENSE.txt")
    package_files(out)
    return out


def zip_package(plugin, staged: Path, manifest) -> tuple[dict, Path]:
    name = f"{plugin.id}-{manifest['version']}.zip"
    target = OUT / name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in package_files(staged):
            relative = path.relative_to(staged)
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


def slim(plugin, manifest):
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
    entry = {
        "id": manifest["id"],
        "name": manifest["name"].strip(),
        "by": manifest["by"].strip(),
        "description": manifest.get("description", "").strip(),
        "tags": manifest.get("tags", []),
        "kinds": kinds_of(manifest),
        "reads": english,
        "official": plugin.official,
        "source": f"{REPOSITORY}/tree/main/{plugin.place}/{plugin.id}",
        "translations": translations,
    }
    if "category" in manifest:
        entry["category"] = manifest["category"]
    return entry


def version_entry(plugin, built, published_at):
    manifest = built["manifest"]
    return {
        "version": manifest["version"],
        "minAppVersion": manifest.get("minAppVersion", "0.0.0"),
        "manifestVersion": manifest.get("manifestVersion", 1),
        "platforms": manifest.get("platforms", DESKTOP),
        "domains": manifest.get("network", {}).get("domains", []),
        "notes": release_notes(plugin.folder, manifest["version"]),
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
                require(item["id"] in ids, f"{key}: {item['id']} is not a plugin here; a plugin no longer published is removed")
                if "replacement" in item:
                    require(item["replacement"] in ids and item["replacement"] != item["id"], f"{key}.replacement must be another plugin")
            if list_name == "removed":
                require(item["id"] not in ids, f"{key}: {item['id']} is still in official/ or community/")
            if list_name == "blocked" and "versions" in item:
                versions = item["versions"]
                require(type(versions) is list and versions and all(type(v) is str and version_key(v) for v in versions), f"{key}.versions must list x.y.z versions")
    return status


def read_categories():
    categories = json.loads((ROOT / "categories.json").read_text())
    ids = {category["id"] for category in categories}
    require(len(ids) == len(categories), "categories.json repeats a category")
    require(all("en" in category["names"] for category in categories), "every category has an English name")
    return categories, ids


def check_plugin(plugin, into: Path, category_ids):
    """Build one plugin from its source into `into/<id>` and check it as
    Oikome would install it. Returns its manifest and the built folder."""
    manifest = source_manifest(plugin)
    require(type(manifest) is dict and version_key(manifest.get("version")), f"{plugin}: versions are three numeric parts, such as 1.2.0")
    if not plugin.official:
        licence_of(plugin)
        # Only Oikome's own plugins carry its name (Obsidian asks the same
        # of community plugins).
        for field in ("id", "name"):
            require("oikome" not in str(manifest.get(field, "")).lower(), f"{plugin}: only Oikome's own plugins have Oikome in their {field}")
    staged = stage(plugin, into)
    manifest = validate_manifest(staged, plugin.official)
    require(manifest.get("category", "") in category_ids | {""}, f"{plugin}: its category is not in categories.json")
    release_notes(plugin.folder, manifest["version"])
    return manifest, staged


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def at(ref, path):
    """A file's text in commit `ref`, or None."""
    shown = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else None


def review(ref, author):
    """What a pull request changes, for whoever merges it, and what a
    community author's pull request may not change."""
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", ref), "--base takes a branch or commit")
    changed = [path for path in git("diff", "--name-only", f"{ref}...HEAD").splitlines() if path]
    touched, other = {}, []
    for path in changed:
        parts = path.split("/")
        if parts[0] in FOLDERS and len(parts) >= 3:
            touched.setdefault(f"{parts[0]}/{parts[1]}", []).append("/".join(parts[2:]))
        else:
            other.append(path)
    notes, problems = [], []
    for key, files in sorted(touched.items()):
        head_path = ROOT / key / MANIFEST
        if not head_path.is_file():
            notes.append(f"- `{key}` is taken out; status.json says why.")
            continue
        head = json.loads(head_path.read_text())
        sites = set(head.get("network", {}).get("domains", []))
        before = at(ref, f"{key}/{MANIFEST}")
        if before is None:
            reach = f"every site it connects to: {', '.join(sorted(sites))}" if sites else "it connects to no site"
            notes.append(f"- **New plugin** `{key}` {head.get('version')}: read its code; {reach}.")
            continue
        base = json.loads(before)
        new_sites = sorted(sites - set(base.get("network", {}).get("domains", [])))
        if any(name not in NOT_SHIPPED for name in files):
            higher = version_key(head.get("version")) and version_key(base.get("version")) and version_key(head["version"]) > version_key(base["version"])
            if not higher:
                problems.append(f"{key}: its files changed, so its version must be higher than {base.get('version')}")
        if new_sites:
            notes.append(f"- **New sites** for `{key}` ({base.get('version')} → {head.get('version')}): {', '.join(new_sites)}. Check that it needs them.")
        else:
            notes.append(f"- Update of `{key}` ({base.get('version')} → {head.get('version')}), no new sites.")

    # A community plugin's pull request opened by someone who is not a
    # maintainer: its author's, adding or changing that one plugin.
    community = sorted(key for key in touched if key.startswith("community/"))
    if author and community:
        if len(community) > 1:
            problems.append("a pull request from a plugin's author adds or changes one community plugin")
        stray = sorted(other) + sorted(key for key in touched if not key.startswith("community/"))
        if stray:
            problems.append(f"a pull request for a community plugin changes only its folder, not {', '.join(stray)}")
        for key in community:
            if at(ref, f"{key}/{MANIFEST}") is not None:
                if author.lower() not in owners_in(at(ref, f"{key}/{OWNERS}")):
                    problems.append(f"{key}: its pull requests come from the authors its {OWNERS} file lists")
            elif author.lower() not in owners_in((ROOT / key / OWNERS).read_text() if (ROOT / key / OWNERS).is_file() else ""):
                problems.append(f"{key}: put your GitHub login, {author}, in its {OWNERS} file")

    summary = "\n".join(["### What this pull request changes", "", *(notes or ["- No plugin."])])
    if problems:
        summary += "\n\n### To fix\n\n" + "\n".join(f"- {problem}" for problem in problems)
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write(summary + "\n")
    require(not problems, f"{len(problems)} to fix")


def try_one(path):
    folder = (ROOT / path).resolve()
    require(folder.parent.name in FOLDERS and folder.parent.parent == ROOT and folder.is_dir(), "--try takes a plugin's folder, such as community/my-plugin")
    plugin = Plugin(folder)
    _, category_ids = read_categories()
    check_plugin(plugin, OUT / "try", category_ids)
    print(f"Built {plugin}. In Oikome, open Plugins, choose Add From Folder and pick {OUT / 'try' / plugin.id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="build and check every plugin without writing dist files")
    parser.add_argument("--base", help="with --check: the branch a pull request goes into, to check what it changes")
    parser.add_argument("--author", help="with --base: who opened the pull request (a GitHub login), when not a maintainer")
    parser.add_argument("--try", dest="try_", metavar="FOLDER", help="build one plugin into dist/try to add from a folder")
    parser.add_argument("--previous", help="the catalog.json published last, to keep earlier versions and dates")
    parser.add_argument("--assets", help="`gh release view catalog --json assets`: what the release holds now")
    parser.add_argument("--now", help="the publication time to record (default: now, UTC)")
    args = parser.parse_args()
    if args.try_:
        try_one(args.try_)
        return
    every = plugins()
    ids = {plugin.id for plugin in every}
    categories, category_ids = read_categories()
    status = read_status(ids)
    if args.check:
        with tempfile.TemporaryDirectory() as into:
            for plugin in every:
                check_plugin(plugin, Path(into), category_ids)
                if not plugin.official:
                    owners = plugin.folder / OWNERS
                    require(owners.is_file() and owners_in(owners.read_text()), f"{plugin}: list its authors' GitHub logins in an {OWNERS} file in its folder")
        community = sum(1 for plugin in every if not plugin.official)
        print(f"Built and checked {len(every)} plugins: {len(every) - community} of Oikome's, {community} from the community")
        if args.base:
            review(args.base, args.author)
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
    official, listed, upload = [], [], []
    for plugin in every:
        manifest = source_manifest(plugin)
        version = manifest["version"]
        name = f"{plugin.id}-{version}.zip"
        before = earlier.get(plugin.id, {})
        versions = {item["version"]: item for item in before.get("versions", [])}
        same = versions.get(version)
        asset = (held or {}).get(name)
        digest = (asset or {}).get("digest") or ""
        if asset is not None and (digest.startswith("sha256:") or same):
            # Published: a version is never built again, so its package and
            # SHA-256 stay what data centers installed.
            entry = {
                "manifest": manifest,
                "download": f"{DOWNLOAD}/{name}",
                "sha256": digest.removeprefix("sha256:") if digest.startswith("sha256:") else same["sha256"],
                "bytes": asset.get("size") or same["bytes"],
            }
            published_at = same["publishedAt"] if same else now
        else:
            manifest, staged = check_plugin(plugin, OUT / "stage", category_ids)
            entry, target = zip_package(plugin, staged, manifest)
            upload.append(target.name)
            published_at = same["publishedAt"] if same and same["sha256"] == entry["sha256"] else now
        if plugin.official:
            official.append(entry)
        versions[version] = version_entry(plugin, entry, published_at)
        kept = [
            item
            for item in versions.values()
            if version_key(item["version"])
            and (held is None or item["version"] == version or f"{plugin.id}-{item['version']}.zip" in held)
        ]
        kept.sort(key=lambda item: version_key(item["version"]), reverse=True)
        kept = kept[:MAX_VERSIONS]
        listing = slim(plugin, manifest)
        listing["listedAt"] = before.get("listedAt", now)
        listing["updatedAt"] = max(item["publishedAt"] for item in kept)
        listing["versions"] = kept
        listed.append(listing)

    def write(name, value, compact=False):
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":")) if compact else json.dumps(value, ensure_ascii=False, indent=2)
        (OUT / name).write_text(text + "\n")

    # Read by Oikome from before the catalog's second schema, which knew only
    # Oikome's own plugins.
    write("index.json", {"schemaVersion": 1, "categories": categories, "plugins": official})
    # Compact: thousands of entries, each with every app language.
    write("catalog.json", {"schemaVersion": 2, "generatedAt": now, "categories": categories, "plugins": listed}, compact=True)
    write("status.json", {"schemaVersion": 1, "generatedAt": now, **status})
    downloads = {}
    for name, asset in (held or {}).items():
        for plugin_id in ids | removed:
            rest = name[len(plugin_id) + 1:] if name.startswith(plugin_id + "-") else ""
            if rest.endswith(".zip") and version_key(rest[:-4]):
                downloads[plugin_id] = downloads.get(plugin_id, 0) + int(asset.get("downloadCount", 0))
    write("downloads.json", {"schemaVersion": 1, "generatedAt": now, "downloads": dict(sorted(downloads.items()))})
    # Only versions not yet published go up, with the catalog files:
    # uploading a ZIP again would also reset its download count.
    names = upload + ["index.json", "catalog.json", "status.json", "downloads.json"]
    (OUT / "upload.txt").write_text("".join(f"{name}\n" for name in names))
    print(f"Built {len(upload)} new plugin packages in {OUT}; {len(listed)} plugins in the catalog")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(f"error: {error}")
