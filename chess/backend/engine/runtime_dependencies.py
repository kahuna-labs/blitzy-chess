from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from threading import RLock
from typing import TypeVar

import chess.polyglot
import chess.syzygy

from backend.app.config import SharedRuntimeConfig
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.concurrency import SearchCacheCoordinator
from backend.engine.search import (
    AIChessSearchEngine,
    InitializedChessSearchResources,
)
from backend.persistence import (
    LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
)


__all__ = ["AISearchRuntimeDependenciesDataAccessManager"]


_T = TypeVar("_T")


class _SynchronousSearchCacheCoordinator(SearchCacheCoordinator):
    """Serializes access to the process engine's shared search caches."""

    def __init__(self) -> None:
        self._lock = RLock()

    def run_cache_operation(self, operation: Callable[[], _T]) -> _T:
        with self._lock:
            return operation()


class AISearchRuntimeDependenciesDataAccessManager:
    """Acquires configured chess resources and writes downloaded artifacts."""

    def __init__(
        self,
        shared_runtime_config: SharedRuntimeConfig,
        artifact_file_store: LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
    ) -> None:
        self._shared_runtime_config = shared_runtime_config
        self._artifact_file_store = artifact_file_store
        self._ai_search_engine = AIChessSearchEngine(
            _SynchronousSearchCacheCoordinator()
        )
        self._opening_book_reader: chess.polyglot.MemoryMappedReader | None = None
        self._syzygy_tablebases: tuple[chess.syzygy.Tablebase, ...] | None = None
        self._initialized_resources: InitializedChessSearchResources | None = None

    @property
    def ai_search_engine(self) -> AIChessSearchEngine:
        """Return the engine whose transposition table is initialized here."""
        return self._ai_search_engine

    def initializeResources(self) -> None:
        self._initialized_resources = None
        self._opening_book_reader = None
        self._syzygy_tablebases = None
        configuration = self._shared_runtime_config.load_and_validate()
        self._opening_book_reader = self._load_opening_book(configuration)
        self.initialize_transposition_table()
        self._syzygy_tablebases = self._load_syzygy_tablebases(configuration)
        self._initialized_resources = InitializedChessSearchResources(
            opening_book_reader=self._opening_book_reader,
            syzygy_tablebases=self._syzygy_tablebases,
        )

    def initialize_transposition_table(self) -> None:
        self._ai_search_engine.initialize_transposition_table()

    def get_initialized_resources(self) -> InitializedChessSearchResources:
        """Return readers retained by successful startup initialization."""
        if self._initialized_resources is None:
            raise RuntimeError("Chess search resources are not initialized.")
        return self._initialized_resources

    def load_opening_book(self) -> None:
        self._initialized_resources = None
        self._opening_book_reader = None
        configuration = self._shared_runtime_config.load_and_validate()
        self._opening_book_reader = self._load_opening_book(configuration)
        self._publish_initialized_resources_if_complete()

    def _load_opening_book(
        self,
        configuration: BackendChessRuntimeConfiguration,
    ) -> chess.polyglot.MemoryMappedReader:
        return chess.polyglot.MemoryMappedReader(
            self._artifact_file_store.resolve_local_path(
                configuration.opening_book_path
            )
        )

    def load_syzygy_tablebases(self) -> None:
        self._initialized_resources = None
        self._syzygy_tablebases = None
        configuration = self._shared_runtime_config.load_and_validate()
        self._syzygy_tablebases = self._load_syzygy_tablebases(configuration)
        self._publish_initialized_resources_if_complete()

    def _load_syzygy_tablebases(
        self,
        configuration: BackendChessRuntimeConfiguration,
    ) -> tuple[chess.syzygy.Tablebase, ...]:
        tablebase_files = tuple(
            path
            for path in self._artifact_file_store.list_files(
                configuration.syzygy_tablebase_path
            )
            if path.suffix in (".rtbw", ".rtbz")
        )
        if not tablebase_files:
            return ()

        tablebase = chess.syzygy.open_tablebase(
            str(
                self._artifact_file_store.resolve_local_path(
                    configuration.syzygy_tablebase_path
                )
            )
        )
        try:
            self._verify_syzygy_files_openable(tablebase)
        except Exception:
            tablebase.close()
            raise
        return (tablebase,)

    @staticmethod
    def _verify_syzygy_files_openable(
        tablebase: chess.syzygy.Tablebase,
    ) -> None:
        # python-chess registers table files in open_tablebase(), but maps them
        # lazily on the first probe. Exercise the same mapping operation during
        # startup, then leave the retained reader to its normal lazy-load policy.
        tables = {
            id(table): table
            for table in (*tablebase.wdl.values(), *tablebase.dtz.values())
        }
        for table in tables.values():
            try:
                table.init_mmap()
            finally:
                table.close()

    def _publish_initialized_resources_if_complete(self) -> None:
        if (
            self._opening_book_reader is not None
            and self._syzygy_tablebases is not None
        ):
            self._initialized_resources = InitializedChessSearchResources(
                opening_book_reader=self._opening_book_reader,
                syzygy_tablebases=self._syzygy_tablebases,
            )

    def writeDownloadedArtifact(self, path: Path, content: bytes) -> None:
        self._shared_runtime_config.load_and_validate()
        self._artifact_file_store.write_bytes(path, content)

    def write_tablebase_artifacts(
        self,
        artifacts: Sequence[tuple[Path, bytes]],
    ) -> None:
        self._shared_runtime_config.load_and_validate()
        for path, content in artifacts:
            self._artifact_file_store.write_bytes(path, content)
