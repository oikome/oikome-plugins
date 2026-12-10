// Copyright 2025 The Oikome Authors
// SPDX-License-Identifier: Apache-2.0

//! What a file-producing source hands back to Oikome, and what the owner
//! picks in Notion. The same shapes as the data center's own (oikome-connect);
//! the plugin keeps its copy so it builds on its own.

#[cfg(feature = "native")]
use async_trait::async_trait;
use serde::{Deserialize, Serialize};

/// A failed pull. Messages never contain credentials.
#[derive(Debug)]
pub enum ConnectError {
    Io(String),
    /// The source's data is not what the connector expects.
    Format(String),
    /// The app's service failed or refused the request.
    Remote(String),
    /// The app rejected the credential with its authentication response.
    TokenRejected(String),
    /// The requested remote object does not exist or is not shared.
    NotFound(String),
    Config(String),
}

impl std::fmt::Display for ConnectError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(message)
            | Self::Format(message)
            | Self::Remote(message)
            | Self::TokenRejected(message)
            | Self::NotFound(message)
            | Self::Config(message) => f.write_str(message),
        }
    }
}

impl std::error::Error for ConnectError {}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct FileProgress {
    pub discovered: u64,
    pub processed: u64,
    pub total: Option<u64>,
    pub stage: String,
    pub current: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FileWrite {
    pub path: String,
    pub bytes: Vec<u8>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FileMove {
    pub from: String,
    pub to: String,
}

#[derive(Debug, Default)]
pub struct FilePull {
    pub writes: Vec<FileWrite>,
    /// Owned files whose paths changed. Destinations with fresh writes are
    /// written directly; the node physically moves only the other files.
    pub moves: Vec<FileMove>,
    /// Every file the connector owns after this pull, including unchanged
    /// files carried over from the previous cursor.
    pub paths: Vec<String>,
    pub cursor: Option<String>,
    /// Whether `paths` is a complete inventory. A complete pull removes only
    /// previously owned paths that are absent from it.
    pub complete: bool,
}

/// A source that produces files, run on this computer (the tests).
#[cfg(feature = "native")]
#[async_trait]
pub trait FileConnector: Send + Sync {
    /// The connector kind, such as `notion`.
    fn kind(&self) -> &'static str;

    /// Read changes since `cursor`, or make a full export when it is `None`.
    async fn pull_files(&self, cursor: Option<&str>) -> Result<FilePull, ConnectError>;

    /// Read with live progress.
    async fn pull_files_with_progress(
        &self,
        cursor: Option<&str>,
        progress: &(dyn Fn(FileProgress) + Send + Sync),
    ) -> Result<FilePull, ConnectError> {
        let _ = progress;
        self.pull_files(cursor).await
    }
}

pub const KIND: &str = "notion";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum NotionRootKind {
    Page,
    Database,
}

/// A page or database the owner picked.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NotionRoot {
    pub id: String,
    pub kind: NotionRootKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub data_source_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
}
