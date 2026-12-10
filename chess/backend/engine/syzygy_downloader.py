from __future__ import annotations

from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import Request, urlopen

from backend.app.config import SharedRuntimeConfig
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.transport import (
    SyzygyArtifactDownloadValidation,
    SyzygyArtifactWireFormat,
)
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.persistence import LocalFilesystemArtifactFileBlobStore


__all__ = ["SyzygyArtifactDownloader"]


_SYZYGY_ARTIFACT_WIRE_FORMAT: SyzygyArtifactWireFormat = {
    "encoding": "binary file bytes",
    "artifactExtensions": (".rtbw", ".rtbz"),
}

SYZYGY_ARTIFACT_MANIFEST: tuple[str, ...] = (
    "KQvK.rtbw",
    "KQvK.rtbz",
)


class SyzygyArtifactDownloader:
    """Downloads manifest-selected Syzygy artifacts and delegates their writes."""

    def __init__(
        self,
        shared_runtime_config: SharedRuntimeConfig,
        runtime_dependencies: AISearchRuntimeDependenciesDataAccessManager,
    ) -> None:
        self._shared_runtime_config = shared_runtime_config
        self._runtime_dependencies = runtime_dependencies

    @staticmethod
    def _manifest_filenames() -> tuple[str, ...]:
        return SYZYGY_ARTIFACT_MANIFEST

    @staticmethod
    def _validate_manifest(
        filenames: tuple[str, ...],
    ) -> tuple[SyzygyArtifactDownloadValidation, ...]:
        if not filenames:
            raise ValueError("The checked-in Syzygy artifact manifest is empty.")

        allowed_extensions = _SYZYGY_ARTIFACT_WIRE_FORMAT[
            "artifactExtensions"
        ]
        descriptors: list[SyzygyArtifactDownloadValidation] = []

        for filename in filenames:
            if (
                PurePosixPath(filename).name != filename
                or "\\" in filename
                or PurePosixPath(filename).suffix not in allowed_extensions
            ):
                raise ValueError(
                    f"Invalid manifest-selected Syzygy filename: {filename!r}"
                )

            descriptor: SyzygyArtifactDownloadValidation = {
                "filename": filename,
                "selectedBy": "checked-in manifest",
                "allowedExtensions": allowed_extensions,
            }
            descriptors.append(descriptor)

        return tuple(descriptors)

    @staticmethod
    def _download_artifact(filename: str) -> bytes:
        url = (
            "https://tablebase.lichess.ovh/tables/standard/3-4-5/"
            f"{quote(filename, safe='')}"
        )
        request = Request(url, method="GET")
        with urlopen(request) as response:
            return response.read()

    def downloadManifestArtifacts(self) -> None:
        configuration: BackendChessRuntimeConfiguration = (
            self._shared_runtime_config.load_and_validate()
        )
        filenames = self._manifest_filenames()
        descriptors = self._validate_manifest(filenames)

        # Retrieve the complete selected set before delegating any writes.
        artifacts: tuple[tuple[Path, bytes], ...] = tuple(
            (
                configuration.syzygy_tablebase_path / descriptor["filename"],
                self._download_artifact(descriptor["filename"]),
            )
            for descriptor in descriptors
        )

        self._runtime_dependencies.write_tablebase_artifacts(artifacts)


def main() -> int:
    artifact_file_store = LocalFilesystemArtifactFileBlobStore()
    shared_runtime_config = SharedRuntimeConfig(artifact_file_store)
    runtime_dependencies = AISearchRuntimeDependenciesDataAccessManager(
        shared_runtime_config,
        artifact_file_store,
    )
    SyzygyArtifactDownloader(
        shared_runtime_config,
        runtime_dependencies,
    ).downloadManifestArtifacts()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
