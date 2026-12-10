from pathlib import Path

from .local_file_system import LocalFileSystem


class SelfPlayArtifactsDataAccessManager:
    def __init__(self, local_file_system: LocalFileSystem) -> None:
        self._local_file_system = local_file_system

    # 
    def write_video_artifact(self, destination: Path, content: bytes) -> None:
        self._local_file_system.writeVideoFile(destination, content)

    # 
    def write_transcript_artifact(
        self,
        destination: Path,
        content: str,
    ) -> None:
        self._local_file_system.writeTranscriptUtf8(destination, content)
