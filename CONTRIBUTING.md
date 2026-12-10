# Publishing a plugin

Anyone can publish a plugin for Oikome here. Once merged, it is listed in
Oikome's Browse, from the community, and data centers can add it and receive
its updates. This guide covers what a plugin can do, how its folder is laid
out, how to try it and how review works.

## What a plugin can do

- **Home cards**: a web page in Oikome's browser sandbox that shows the
  collections its owner picks for it.
- **Sources**: a WebAssembly component that brings data into a collection.
  It reaches only the sites it declares, through Oikome, once the owner agrees,
  and never sees the owner's keys.
- **Previews**: a WebAssembly component that is given one file and returns a
  picture of it.

Setting up AI clients (MCP clients) is left to Oikome's own plugins: Oikome
does that outside any sandbox, by changing a file on the owner's computer or
giving them a command to run.

The manifest and what each kind may do are described in the main
repository's [plugin SDK](https://github.com/oikome/oikome/blob/main/packages/plugin-sdk/README.md).
Sources and previews are written in Rust against the contracts in
[`crates/oikome-sandbox/wit`](https://github.com/oikome/oikome/tree/main/crates/oikome-sandbox/wit);
copy the one you need into your plugin's `wit/` folder.
`official/raw-preview` is a complete preview to start from.

## Your plugin's folder

A plugin is one folder, `community/<id>/`:

| File | What it is |
| --- | --- |
| `oikome-plugin.json` | The manifest. `id` is the folder's name: lowercase letters, digits and hyphens, up to 40. `by` is your name. `version` is three numbers, such as `1.0.0`. English is required; other languages go in `translations`. |
| Your code | Web files as they are; or `package.json` with `package-lock.json`, whose `npm run build` writes the plugin's files to `dist/`; or a Rust crate, `Cargo.toml` with `Cargo.lock`, whose one `cdylib` is the WebAssembly `entry` the manifest names. |
| `LICENSE` | MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC or Zlib. It is shipped with the plugin as `LICENSE.txt`. |
| `OWNERS` | The GitHub logins of the plugin's authors, one a line. Only they open its pull requests. |
| `CHANGELOG.md` | A section for each version, headed `## 1.0.0`. Oikome shows it with the update. |
| `README.md` | Optional, for people reading the repository. |

Commit source, not built files: CI builds every plugin from its folder, and a
committed `.wasm` file is refused. Bundle or minify with npm, not by hand.
Only Oikome's own plugins carry Oikome's name, in their id, name or maker.

## Try it

```sh
python3 scripts/build.py --try community/<id>
```

builds your plugin into `dist/try/<id>`. In Oikome, open Plugins, choose Add
From Folder and pick that folder. Then run

```sh
python3 scripts/build.py --check
```

which builds and checks every plugin as CI does. You need Python 3; Node.js
and npm for an npm plugin; Rust with `rustup target add wasm32-unknown-unknown`
for a Rust one.

## Submit it

Fork this repository, add your folder and open a pull request. A pull request
adds or changes one plugin and nothing outside its folder. CI builds it,
checks it and writes a summary for the maintainer: whether it is a new plugin,
an update, or an update that connects to new sites.

A maintainer merges every pull request. For a new plugin they read its code
and check that each site it declares is needed for what it does; for an update
they look again at any new site. Once merged, the catalog is published within
minutes, and data centers see the plugin when they next check (every 12
hours, or when the owner chooses Check Now on the Plugins page).

## Update it

Raise `version`, add its `CHANGELOG.md` section, and open a pull request from
an account in `OWNERS`. A published version never changes, so any change to
what the plugin ships needs a higher version. Data centers install updates by
themselves unless their owner turned that off; an update that connects to new
sites waits until the owner agrees.

## Report a plugin

Use the "Report a plugin" issue form for a plugin that is harmful, broken or
no longer maintained. Maintainers can mark a plugin as no longer maintained,
remove it from the catalog, or block it, which turns it off wherever it is
installed until it is no longer blocked.

A vulnerability, in a plugin or in how Oikome runs plugins, is reported
privately instead, as [SECURITY.md](SECURITY.md) says.
