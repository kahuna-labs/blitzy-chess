from pathlib import Path
from typing import BinaryIO, ContextManager, TextIO

from .persistence_contracts import (
    LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore as _FileBlobStore,
)


class LocalFileSystem(_FileBlobStore):
    def open_text_for_read(self, path: Path) -> ContextManager[TextIO]:
        return path.open("r", encoding="utf-8")

    def open_binary_for_read(self, path: Path) -> ContextManager[BinaryIO]:
        return path.open("rb")

    def list_files(self, directory: Path) -> tuple[Path, ...]:
        return tuple(sorted(path for path in directory.iterdir() if path.is_file()))

    def write_bytes(self, path: Path, content: bytes) -> None:
        path.write_bytes(content)

    def write_utf8(self, path: Path, content: str) -> None:
        path.write_text(content, encoding="utf-8")

    def writeVideoFile(self, destination: Path, content: bytes) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.write_bytes(destination, content)

    def writeTranscriptUtf8(self, destination: Path, content: str) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.write_utf8(destination, content)
