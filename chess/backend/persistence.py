from pathlib import Path
from typing import BinaryIO, ContextManager, Protocol, TextIO


class LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore(Protocol):
    def open_text_for_read(self, path: Path) -> ContextManager[TextIO]: ...

    def open_binary_for_read(self, path: Path) -> ContextManager[BinaryIO]: ...

    def list_files(self, directory: Path) -> tuple[Path, ...]: ...

    def resolve_local_path(self, path: Path) -> Path: ...

    def write_bytes(self, path: Path, content: bytes) -> None: ...

    def write_utf8(self, path: Path, content: str) -> None: ...


class LocalFilesystemArtifactFileBlobStore:
    """Provides the repository's authoritative local-file access operations."""

    def open_text_for_read(self, path: Path) -> ContextManager[TextIO]:
        return path.open("r", encoding="utf-8")

    def open_binary_for_read(self, path: Path) -> ContextManager[BinaryIO]:
        return path.open("rb")

    def list_files(self, directory: Path) -> tuple[Path, ...]:
        return tuple(path for path in directory.iterdir() if path.is_file())

    def resolve_local_path(self, path: Path) -> Path:
        """Return the same path as a local reader API's filesystem input."""
        return path

    def write_bytes(self, path: Path, content: bytes) -> None:
        with path.open("wb") as artifact:
            artifact.write(content)

    def write_utf8(self, path: Path, content: str) -> None:
        with path.open("w", encoding="utf-8") as artifact:
            artifact.write(content)
