from pathlib import Path

from backend.contracts.failures import RuntimeFailure
from backend.persistence import (
    LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
)


class ObservabilityDashboardArtifactDataAccessManager:
    def __init__(
        self,
        file_blob_store: LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
        template_path: Path,
    ) -> None:
        self._file_blob_store = file_blob_store
        self._template_path = template_path

    def read_template(self) -> str | RuntimeFailure:
        try:
            with self._file_blob_store.open_text_for_read(
                self._template_path
            ) as template_file:
                return template_file.read()
        except (OSError, UnicodeError):
            return RuntimeFailure(
                failure_class="artifact_io",
                operation="read_dashboard_template",
                message="The dashboard template could not be read.",
            )
