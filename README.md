# Oikome Plugins

Official plugin packages for [Oikome](https://github.com/oikome/oikome).

This repository is independent of the main application's source and release
cycle. Packages in `packages/` use the same public `oikome-plugin.json` manifest
and runtime rules as external packages installed from a local folder. Official
status grants no additional permissions.

## Catalog and releases

Run `python3 scripts/build.py --check` to validate every manifest, package,
release note and `status.json` without writing any files. It applies the same
manifest fields, capability limits, safe paths and MCP configuration rules as
installation in Oikome.

`python3 scripts/build.py` performs those checks, creates a deterministic ZIP per
package version and writes these files to `dist/`:

- `catalog.json` (schema 2) is what Oikome browses and checks for updates. Each
  plugin has a slim entry: its name and description in every app language, its
  maker, category, tags, kinds of capability, what its cards read, whether it
  is official, a link to its source, when it was listed and last updated, and
  up to 20 versions, newest first. Each version records its `minAppVersion`,
  `manifestVersion`, platforms, network domains, release notes, publication
  time, download URL, byte size and SHA-256. The complete manifest stays in
  the ZIP and is read at installation.
- `downloads.json`: each plugin's downloads, summed over its versions' ZIPs.
- `status.json`: the plugins that are no longer maintained, removed from the
  catalog or blocked (below).
- `index.json` (schema 1): the complete manifests, for Oikome from before
  `catalog.json`.

Earlier versions come from the catalog published last: the workflow downloads
it and the release's asset list and passes them as `--previous` and `--assets`.
A version stays listed while its ZIP is still in the release. A plugin that
was in the last catalog and is no longer in `packages/` must be listed as
removed in `status.json`, with its reason, or the build fails. No generated
ZIP or catalog file is committed to the source repository.

The catalog workflow publishes those files to the `catalog` GitHub Release on
every change to `main` and once a day, for the download counts. It uploads only
new or changed ZIPs, because uploading one again resets its download count.
Oikome reads `releases/latest/download/catalog.json` and its two companions when
it starts and every 12 hours, keeps them, downloads the version it chooses,
verifies its size and SHA-256, checks that its manifest matches the catalog
entry, and then uses the ordinary plugin installation lifecycle. HTTPS and the
release digest provide transport and content integrity; publisher signing is a
separate future trust feature.

## Release notes

A package may keep a `CHANGELOG.md` beside its manifest, with a section per
version headed `## 1.2.0`. The section for the version being published becomes
that version's notes in the catalog (up to 2,000 characters). The file is not
shipped in the ZIP.

## No longer maintained, removed and blocked

`status.json` is kept by hand. Each entry names a plugin `id` and a `reason` in
English (up to 300 characters, one line), with optional `translations` keyed
by language tag.

- `deprecated`: still published, but no longer maintained. Optional
  `replacement` names another package. Oikome no longer offers it in Browse;
  those who have it keep it and see the reason.
- `removed`: no longer published, and not harmful. Those who have it keep it,
  without updates, and see the reason.
- `blocked`: harmful or badly broken. Oikome turns it off where it is
  installed and does not let it be turned on while it is listed. Optional
  `versions` limits the block to those versions. Taking an entry out restores
  each owner's own choice.

Packages must address a concrete user need and validate real data behavior in
the main repository. Do not add packages merely to demonstrate the catalog.

## System support and application compatibility

A manifest may declare `platforms`, keyed by `macos`, `windows`, `linux`, `ios`,
`android` or `harmonyos`, with `stable` or `beta` for each supported system. An
omitted system is unsupported, and an empty object is invalid. A manifest from
before this field defaults to stable support on macOS, Windows and Linux, with
no phone support. `minAppVersion` is an optional `major.minor.patch` Oikome
version; three numeric parts are required when it is present. Oikome hides
unavailable offers and refuses installation when the data center's system or
application version does not meet these declarations; from the catalog it
installs the newest version that meets them.

`manifestVersion` names the plugin interface a package is written for. Only
`1` exists, and a package written for it leaves the field out, because Oikome
from before the field refuses manifests that have it. When a later interface
replaces one an Oikome no longer supports, that Oikome shows the package as not
compatible and does not run it.

iPhone support is limited to official card packages reviewed with and bundled
into the app release. The phone does not download plugin pages from the data
center or offer plugin installation.

## Package kinds

Dashboard cards use the existing browser sandbox. Source declarations configure
existing node connectors without loading package code. A preview that names an
`entry` runs that WebAssembly component in the node's sandbox, once per file: it
reads the one file it is given and nothing else, within the node's limits of
memory, time and result size; a preview without an entry is metadata only. MCP
client declarations use the generic manual/JSON/TOML setup flow. No capability
inherits another kind's runtime privileges.

## Packages with code

A package ships only what Oikome loads: its manifest, web files and built
components. The source of a component is in `sources/<id>/`, outside the
package, with the contract it is built against (`wit/preview.wit`, a copy of
the main repository's `crates/oikome-sandbox/wit/preview.wit`).

`sources/raw-preview` is RAW Preview: the JPEG a camera stored inside its RAW
file (CR2, CR3, NEF, ARW, DNG, ORF, PEF, RAF), taken out as it is. Nothing is
developed and no RAW decoder is used. `scripts/build-raw-preview.sh` runs its
tests, builds it for `wasm32-unknown-unknown` and writes
`packages/raw-preview/preview.wasm`, which is committed: the catalog workflow
packages what is in `packages/` and builds no code. Change the source and the
component together.

## Add an official package

1. Create `packages/<id>/oikome-plugin.json` and its web files, if any.
2. Follow the public SDK contract in the main repository's
   `packages/plugin-sdk/README.md` and provide every app language.
3. Add a `CHANGELOG.md` section for the version, run `python3 scripts/build.py`
   and inspect `dist/catalog.json`.
4. Review the package's permissions, fidelity limits and real-node behavior in
   the main repository before publishing it.

All packages and tooling are Apache-2.0.
