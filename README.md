# Oikome Plugins

The plugins for [Oikome](https://github.com/oikome/oikome): Oikome's own, in
`official/`, and the community's, in `community/`, one folder a plugin, named
by its id. Where a plugin is kept says who publishes it; nothing in its
manifest does. To publish a plugin of your own, see
[CONTRIBUTING.md](CONTRIBUTING.md).

This repository is independent of the main application's source and release
cycle. Every plugin uses the same public `oikome-plugin.json` manifest and
runtime rules as a package added from a folder, and being Oikome's grants no
permission at runtime. Only Oikome's own plugins declare MCP clients, which
Oikome sets up outside any sandbox.

## Built from source

No built file is committed. `scripts/build.py` builds each plugin from its
folder:

- Web files (a card's HTML, JavaScript and CSS) are packaged as they are.
- A folder with `package.json` is built with npm from its committed
  `package-lock.json`: `npm ci --ignore-scripts`, then `npm run build`, which
  writes the plugin's files to `dist/`. The package is the manifest and `dist/`.
- A folder with `Cargo.toml` is a Rust crate with one `cdylib`, built from its
  committed `Cargo.lock` for `wasm32-unknown-unknown` and made a WebAssembly
  component by `tools/componentize`. The component is written where the
  manifest's one WebAssembly `entry` names it; the crate's own files
  (`Cargo.toml`, `Cargo.lock`, `build.rs`, `src/`, `wit/`, `tests/`) are not
  packaged.

`CHANGELOG.md`, `README.md`, `LICENSE` and `OWNERS` stay beside a plugin and
are not packaged, except that a community plugin's licence ships as
`LICENSE.txt`.

Run `python3 scripts/build.py --check` to build and check every plugin, and
`status.json`, without writing `dist/`. It applies the same manifest fields,
capability limits, safe paths and MCP configuration rules as installation in
Oikome. `--check --base origin/main` also checks what a branch changes: a
plugin whose packaged files changed needs a higher version. `python3
scripts/build.py --try community/<id>` builds one plugin into `dist/try/<id>`,
to add in Oikome with Add From Folder. Building needs Python 3, Node.js and
npm for npm plugins, and Rust with the `wasm32-unknown-unknown` target for
Rust ones.

## Catalog and releases

`python3 scripts/build.py` builds the versions not yet published, as one
deterministic ZIP each, and writes these files to `dist/`:

- `catalog.json` (schema 2) is what Oikome browses and checks for updates. Each
  plugin has a slim entry: its name and description in every app language, its
  maker, category, tags, kinds of capability, what its cards read, whether it
  is Oikome's, a link to its folder, when it was listed and last updated, and
  up to 20 versions, newest first. Each version records its `minAppVersion`,
  `manifestVersion`, platforms, network domains, release notes, publication
  time, download URL, byte size and SHA-256. The complete manifest stays in
  the ZIP and is read at installation.
- `downloads.json`: each plugin's downloads, summed over its versions' ZIPs.
- `status.json`: the plugins that are no longer maintained, removed from the
  catalog or blocked (below).
- `index.json` (schema 1): the complete manifests of Oikome's own plugins, for
  Oikome from before `catalog.json`, which knew no others.

Earlier versions come from the catalog published last: the workflow downloads
it and the release's asset list and passes them as `--previous` and `--assets`.
A version stays listed while its ZIP is still in the release. A version the
release already holds is never built again: its ZIP and SHA-256 stay what data
centers installed. A plugin that was in the last catalog and is no longer in
`official/` or `community/` must be listed as removed in `status.json`, with
its reason, or the build fails.

The catalog workflow publishes those files to the `catalog` GitHub Release on
every change to `main` and once a day, for the download counts. One job builds
the plugins, running their build steps, with no right to change the repository
or its releases; a second job only uploads what it built: the new versions'
ZIPs, because uploading one again resets its download count, and the catalog
files. Pull requests are checked by the check workflow, which builds every
plugin and summarises the change for the maintainer who merges it.
Oikome reads `releases/latest/download/catalog.json` and its two companions when
it starts and every 12 hours, keeps them, downloads the version it chooses,
verifies its size and SHA-256, checks that its manifest matches the catalog
entry, and then uses the ordinary plugin installation lifecycle. HTTPS and the
release digest provide transport and content integrity; publisher signing is a
separate future trust feature.

## Release notes

A plugin may keep a `CHANGELOG.md` beside its manifest, with a section per
version headed `## 1.2.0`. The section for the version being published becomes
that version's notes in the catalog (up to 2,000 characters). The file is not
shipped in the ZIP.

## No longer maintained, removed and blocked

`status.json` is kept by hand. Each entry names a plugin `id` and a `reason` in
English (up to 300 characters, one line), with optional `translations` keyed
by language tag.

- `deprecated`: still published, but no longer maintained. Optional
  `replacement` names another plugin. Oikome no longer offers it in Browse;
  those who have it keep it and see the reason.
- `removed`: no longer published, and not harmful. Those who have it keep it,
  without updates, and see the reason.
- `blocked`: harmful or badly broken. Oikome turns it off where it is
  installed and does not let it be turned on while it is listed. Optional
  `versions` limits the block to those versions. Taking an entry out restores
  each owner's own choice.

Anyone can report a plugin with the repository's "Report a plugin" issue form;
maintainers decide what goes into `status.json`.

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

## RAW Preview

`official/raw-preview` is RAW Preview: the JPEG a camera stored inside its RAW
file (CR2, CR3, NEF, ARW, DNG, ORF, PEF, RAF, RW2), taken out as it is. Nothing
is developed and no RAW decoder is used. It is a Rust crate built against
`wit/preview.wit`, a copy of the main repository's
`crates/oikome-sandbox/wit/preview.wit`; `cargo test` in its folder tries the
reader on this computer, and the build writes its component as `preview.wasm`.

## Notion

`official/notion` syncs Notion pages and databases as Markdown files, their
attachments, and one CSV per data source. It is a Rust crate built against
`wit/source.wit`, a copy of the main repository's
`crates/oikome-sandbox/wit/source.wit`; the build writes its component as
`connector.wasm`, which reaches Notion only through Oikome, at the sites its
manifest declares. `cargo test --features native` in its folder runs its
tests on this computer; with `OIKOME_TEST_NOTION_TOKEN` and
`OIKOME_TEST_NOTION_PAGE` set, they also sync a real Notion page.

## Oikome's own plugins

1. Create `official/<id>/oikome-plugin.json` and its files.
2. Follow the public SDK contract in the main repository's
   `packages/plugin-sdk/README.md` and provide every app language.
3. Add a `CHANGELOG.md` section for the version, run `python3 scripts/build.py`
   and inspect `dist/catalog.json`.
4. Review the plugin's permissions, fidelity limits and real-node behavior in
   the main repository before publishing it. Each must address a concrete user
   need; none is added merely to demonstrate the catalog.

Oikome's own plugins and the tooling are Apache-2.0; each community plugin is
under the licence in its folder.
