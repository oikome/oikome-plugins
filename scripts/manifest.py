#!/usr/bin/env python3
# Copyright 2025 The Oikome Authors
# SPDX-License-Identifier: Apache-2.0

import json
from pathlib import Path
import unicodedata

MAX_FILES = 200
MAX_BYTES = 8 * 1024 * 1024
MAX_DEPTH = 4
MAX_LANGUAGES = 40
KINDS = {"html", "js", "css", "json", "svg", "png", "jpg", "jpeg", "webp", "gif", "woff2", "txt", "md", "wasm"}
SHAPES = {"table", "photos", "notes", "series", "any"}
COLUMNS = {"date", "number", "text", "image", "bool"}
SOURCE_KINDS = {"files", "rustfs", "photos", "notes", "csv", "flomo-export", "flomo-mcp", "notion"}
PLATFORMS = {"macos", "windows", "linux", "ios", "android", "harmonyos"}
SUPPORT = {"stable", "beta"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def object_at(value, key, allowed):
    require(type(value) is dict, f"{key} must be an object")
    unknown = set(value) - set(allowed)
    require(not unknown, f"{key} has unknown fields: {', '.join(sorted(unknown))}")
    return value


def string_at(value, key, maximum, required=True):
    require(type(value) is str, f"{key} must be a string")
    value = value.strip()
    require((not required or bool(value)) and len(value) <= maximum, f"{key} must be up to {maximum} characters")
    require(not any(unicodedata.category(char) == "Cc" for char in value), f"{key} must be one line")
    return value


def valid_id(value):
    return (
        type(value) is str
        and len(value.encode()) <= 40
        and bool(value)
        and value[0].isascii()
        and value[0].islower()
        and all(char.isascii() and (char.islower() or char.isdigit() or char == "-") for char in value)
    )


def safe_path(path):
    if type(path) is not str or not path or len(path.encode()) > 200:
        return False
    parts = path.split("/")
    return (
        len(parts) <= MAX_DEPTH
        and all(part and not part.startswith(".") and all(char.isascii() and (char.isalnum() or char in "._-") for char in part) for part in parts)
        and path.rsplit(".", 1)[-1].lower() in KINDS
    )


def valid_network_domain(value):
    if type(value) is not str or not value or len(value) > 253 or "." not in value or value == "localhost":
        return False
    if not value.isascii() or value.lower() != value or any(not (char.islower() or char.isdigit() or char in ".-") for char in value):
        return False
    try:
        import ipaddress
        ipaddress.ip_address(value)
        return False
    except ValueError:
        pass
    # URL parsers read a name ending in a number, such as 1.2.3, as an IPv4
    # address. No top-level domain is all digits.
    if value.rsplit(".", 1)[-1].isdigit():
        return False
    return all(
        part
        and len(part) <= 63
        and not part.startswith("-")
        and not part.endswith("-")
        and all(char.isascii() and (char.islower() or char.isdigit() or char == "-") for char in part)
        for part in value.split(".")
    )


def valid_language(tag):
    return (
        type(tag) is str
        and 0 < len(tag.encode()) <= 20
        and all(part and len(part.encode()) <= 8 and part.isascii() and part.isalnum() for part in tag.split("-"))
    )


def validate_text(value, key):
    value = object_at(value, key, {"name", "description", "reads", "cards", "sources", "mcpClients"})
    for field, maximum in (("name", 60), ("description", 300), ("reads", 200)):
        if field in value:
            string_at(value[field], f"{key}.{field}", maximum)
    for field in ("cards", "sources", "mcpClients"):
        translations = value.get(field, {})
        require(type(translations) is dict, f"{key}.{field} must be an object")
        for capability, text in translations.items():
            text = object_at(text, f"{key}.{field}.{capability}", {"name", "description", "reads", "cards", "sources", "mcpClients"})
            if "name" in text:
                string_at(text["name"], f"{key}.{field}.{capability}.name", 60)
            if "reads" in text:
                string_at(text["reads"], f"{key}.{field}.{capability}.reads", 200)


def validate_client_config(config, key):
    config = object_at(config, key, {"format", "homeEnv", "directory", "file", "root", "headers"})
    require(config.get("format") in {"json", "toml"}, f"{key}.format must be json or toml")
    home = config.get("homeEnv")
    require(type(home) is str and len(home) <= 80 and home.endswith("_HOME") and all(char.isascii() and (char.isupper() or char.isdigit() or char == "_") for char in home), f"{key}.homeEnv is invalid")
    for field in ("directory", "file"):
        value = config.get(field)
        require(type(value) is str and 0 < len(value) <= 80 and value not in {".", ".."} and all(char.isascii() and (char.isalnum() or char in "._-") for char in value), f"{key}.{field} is invalid")
    for field in ("root", "headers"):
        value = config.get(field)
        require(type(value) is str and 0 < len(value) <= 40 and value[0].isascii() and value[0].isalpha() and all(char.isascii() and (char.isalnum() or char == "_") for char in value), f"{key}.{field} is invalid")
    require(config["file"].endswith("." + config["format"]), f"{key}.file must match its format")


def validate_manifest(package: Path, official: bool = True) -> dict:
    """The manifest of a built package, whose files are all in `package`."""
    manifest = json.loads((package / "oikome-plugin.json").read_text())
    manifest = object_at(manifest, "manifest", {"id", "name", "by", "version", "minAppVersion", "manifestVersion", "platforms", "description", "category", "tags", "reads", "card", "entry", "capabilities", "network", "translations"})
    require(valid_id(manifest.get("id")), "the plugin id is invalid")
    require(manifest["id"] == package.name, "the plugin id must equal its package folder")
    string_at(manifest.get("name"), "name", 60)
    string_at(manifest.get("by"), "by", 60)
    if official:
        require(manifest["by"] == "Oikome", "Oikome's own plugins name Oikome as their maker")
    else:
        require("oikome" not in manifest["by"].lower(), "only Oikome's own plugins name Oikome as their maker")
    version = string_at(manifest.get("version"), "version", 20)
    require(all(char.isascii() and (char.isalnum() or char in ".-+") for char in version), "version is invalid")
    if "minAppVersion" in manifest:
        minimum = string_at(manifest["minAppVersion"], "minAppVersion", 20)
        parts = minimum.split(".")
        require(len(parts) == 3 and all(part and part.isascii() and part.isdigit() for part in parts), "minAppVersion must be three numeric parts, such as 0.3.0")
    if "manifestVersion" in manifest:
        # The plugin interface the package is written for. Only 1 exists; a
        # package written for 1 leaves it out, which older Oikome requires.
        require(manifest["manifestVersion"] == 1 and type(manifest["manifestVersion"]) is int, "manifestVersion must be 1")
    if "platforms" in manifest:
        platforms = manifest["platforms"]
        require(type(platforms) is dict and bool(platforms), "platforms must name at least one supported system")
        for platform, support in platforms.items():
            require(platform in PLATFORMS, f"platforms.{platform} is not a supported system name")
            require(type(support) is str and support in SUPPORT, f"platforms.{platform} has invalid value {support}; expected stable or beta")
    string_at(manifest.get("description", ""), "description", 300, False)
    if "category" in manifest:
        category = string_at(manifest["category"], "category", 40)
        require(valid_id(category), "category is invalid")
    tags = manifest.get("tags", [])
    require(type(tags) is list and len(tags) <= 12, "a plugin declares up to 12 tags")
    for tag in tags:
        string_at(tag, "tag", 40)
    capabilities = object_at(manifest.get("capabilities", {}), "capabilities", {"cards", "sources", "preview", "mcpClients"})
    cards = capabilities.get("cards", [])
    sources = capabilities.get("sources", [])
    previews = capabilities.get("preview", [])
    clients = capabilities.get("mcpClients", [])
    require(all(type(values) is list for values in (cards, sources, previews, clients)), "capabilities must be lists")
    if not cards and "reads" in manifest:
        reads = object_at(manifest["reads"], "reads", {"what", "shape", "columns"})
        card = object_at(manifest.get("card", {}), "card", {"width", "height"})
        cards = [{"id": "card", "name": manifest["name"], "reads": reads["what"], "shape": reads["shape"], "columns": reads.get("columns", []), "width": card.get("width", 4), "height": card.get("height", 240), "entry": manifest.get("entry", "index.html")}]
    require(cards or sources or previews or clients, "a plugin must declare at least one capability")
    # An MCP client changes a file on the owner's computer or gives them a
    # command to run, outside any sandbox: only Oikome's own plugins have one.
    require(official or not clients, "MCP clients are Oikome's own; community plugins offer cards, sources and previews")
    for kind, values in (("cards", cards), ("sources", sources), ("preview", previews), ("mcpClients", clients)):
        require(len(values) <= 16, f"a plugin declares up to 16 {kind}")
    card_ids = set()
    for index, card in enumerate(cards):
        key = f"cards[{index}]"
        card = object_at(card, key, {"id", "name", "reads", "shape", "columns", "width", "height", "entry"})
        require(valid_id(card.get("id")) and card["id"] not in card_ids, f"{key}.id is invalid or repeated")
        card_ids.add(card["id"])
        string_at(card.get("name"), f"{key}.name", 60)
        string_at(card.get("reads"), f"{key}.reads", 200)
        require(card.get("shape") in SHAPES, f"{key}.shape is invalid")
        require(type(card.get("columns", [])) is list and set(card.get("columns", [])) <= COLUMNS, f"{key}.columns is invalid")
        require(type(card.get("width")) is int and 4 <= card["width"] <= 12, f"{key}.width is invalid")
        require(type(card.get("height")) is int and 120 <= card["height"] <= 600, f"{key}.height is invalid")
        require(safe_path(card.get("entry")) and card["entry"].endswith(".html"), f"{key}.entry is invalid")
        require((package / card["entry"]).is_file(), f"{key}.entry is missing")
    source_ids = set()
    for index, source in enumerate(sources):
        key = f"sources[{index}]"
        source = object_at(source, key, {"id", "name", "kind", "entry"})
        require(valid_id(source.get("id")) and source["id"] not in source_ids, f"{key}.id is invalid or repeated")
        source_ids.add(source["id"])
        string_at(source.get("name"), f"{key}.name", 60)
        require(source.get("kind") in SOURCE_KINDS, f"{key}.kind is invalid")
        if "entry" in source:
            require(safe_path(source["entry"]) and source["entry"].endswith(".wasm"), f"{key}.entry is invalid")
            require((package / source["entry"]).read_bytes().startswith(b"\0asm"), f"{key}.entry is not WebAssembly")
    if "network" in manifest:
        network = object_at(manifest["network"], "network", {"domains", "secrets"})
        domains = network.get("domains", [])
        secrets = network.get("secrets", [])
        require(type(domains) is list and 1 <= len(domains) <= 16, "network.domains must have 1 to 16 entries")
        require(type(secrets) is list and len(secrets) <= 16, "network.secrets must have up to 16 entries")
        require(any("entry" in source for source in sources), "network access needs a source's WebAssembly entry")
        unique = set()
        for index, domain in enumerate(domains):
            require(valid_network_domain(domain) and domain not in unique, f"network.domains[{index}] is invalid or repeated")
            unique.add(domain)
        secret_ids = set()
        for index, secret in enumerate(secrets):
            key = f"network.secrets[{index}]"
            secret = object_at(secret, key, {"id", "domains"})
            require(valid_id(secret.get("id")) and secret["id"] not in secret_ids, f"{key}.id is invalid or repeated")
            secret_ids.add(secret["id"])
            targets = secret.get("domains", [])
            require(type(targets) is list and bool(targets) and all(target in unique for target in targets), f"{key}.domains must be declared network domains")
    preview_ids = set()
    for index, preview in enumerate(previews):
        key = f"preview[{index}]"
        preview = object_at(preview, key, {"id", "name", "formats", "entry"})
        require(valid_id(preview.get("id")) and preview["id"] not in preview_ids, f"{key}.id is invalid or repeated")
        preview_ids.add(preview["id"])
        string_at(preview.get("name"), f"{key}.name", 60)
        formats = preview.get("formats")
        require(type(formats) is list and 1 <= len(formats) <= 32, f"{key}.formats is invalid")
        require(all(type(value) is str and 0 < len(value) <= 32 and all(char.isascii() and (char.islower() or char.isdigit()) for char in value) for value in formats), f"{key}.formats is invalid")
        if "entry" in preview:
            require(safe_path(preview["entry"]) and preview["entry"].endswith(".wasm"), f"{key}.entry is invalid")
            require((package / preview["entry"]).read_bytes().startswith(b"\0asm"), f"{key}.entry is not WebAssembly")
    client_ids = set()
    for index, client in enumerate(clients):
        key = f"mcpClients[{index}]"
        client = object_at(client, key, {"id", "name", "command", "config"})
        require(valid_id(client.get("id")) and client["id"] not in client_ids, f"{key}.id is invalid or repeated")
        client_ids.add(client["id"])
        string_at(client.get("name"), f"{key}.name", 60)
        if "command" in client:
            command = string_at(client["command"], f"{key}.command", 500)
            require("{url}" in command and "{token}" in command, f"{key}.command needs url and token placeholders")
        elif "config" in client:
            validate_client_config(client["config"], f"{key}.config")
        else:
            require(False, f"{key} needs a command or config")
    translations = manifest.get("translations", {})
    require(type(translations) is dict and len(translations) <= MAX_LANGUAGES, "translations are invalid")
    for tag, text in translations.items():
        require(valid_language(tag), f"invalid language tag: {tag}")
        validate_text(text, f"translations.{tag}")
    return manifest


def package_files(package: Path):
    files = sorted(path for path in package.rglob("*") if path.is_file())
    require(len(files) <= MAX_FILES, "a package has too many files")
    require(sum(path.stat().st_size for path in files) <= MAX_BYTES, "a package is too large")
    for path in files:
        relative = path.relative_to(package)
        require(not path.is_symlink(), f"{relative} is a link")
        require(safe_path(relative.as_posix()), f"{relative} is not an allowed package file")
    return files
