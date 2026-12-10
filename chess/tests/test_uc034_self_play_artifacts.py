from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.self_play.artifacts_data_access import SelfPlayArtifactsDataAccessManager
from scripts.self_play.local_file_system import LocalFileSystem


def test_self_play_artifacts_are_written_under_missing_parent_directories() -> None:
    # The temporary root is test-only; production supplies the required video
    # path and transcript destination through the same artifact manager.
    with TemporaryDirectory(prefix="uc034-artifacts-") as temporary_directory:
        root = Path(temporary_directory)
        manager = SelfPlayArtifactsDataAccessManager(LocalFileSystem())
        video_destination = root / "backend" / "games" / "self_play_20261210_120000.mp4"
        transcript_destination = root / "transcripts" / "self_play.txt"
        video_content = b"converted MP4 bytes"
        transcript_content = "YouTube chapters\n00:00 Self-play\n"

        manager.write_video_artifact(video_destination, video_content)
        manager.write_transcript_artifact(
            transcript_destination,
            transcript_content,
        )

        assert video_destination.read_bytes() == video_content
        assert transcript_destination.read_text(encoding="utf-8") == transcript_content
