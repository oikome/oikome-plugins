// Copyright 2025 The Oikome Authors
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

//! Notion pages and databases as ordinary GitHub-flavored Markdown, their
//! attachments, and one CSV per data source.
//!
//! Built for `wasm32-unknown-unknown`, this crate is the Notion plugin's
//! source component (`guest`), which reaches Notion through Oikome. With the
//! `native` feature it also runs on this computer, for its tests.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet, VecDeque};
use std::time::Duration;
#[cfg(feature = "native")]
use std::time::Instant;

use async_trait::async_trait;
use futures::future::BoxFuture;
#[cfg(feature = "native")]
use futures::StreamExt;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
#[cfg(feature = "native")]
use zeroize::Zeroizing;

#[cfg(feature = "native")]
use connect::{FileConnector, FilePull, FileWrite};
use connect::{ConnectError, FileMove, FileProgress};

mod api;
pub mod connect;
mod discovery;
mod markdown;
mod output;
mod paths;
mod sync;
#[cfg(target_arch = "wasm32")]
mod guest;

pub use api::{
    sync_summary as notion_sync_summary, NotionSearchItem, NotionSource, NotionSyncSummary,
    NotionTransport, API, NOTION_VERSION,
};
pub use connect::{NotionRoot, NotionRootKind, KIND};
pub use output::{CollectOutput, FileOutput, ProducedFile};
pub use sync::PullOutput;

#[cfg(all(test, feature = "native"))]
mod real_tests;
#[cfg(all(test, feature = "native"))]
mod tests;
