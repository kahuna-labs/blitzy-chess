# Self-play artifacts

## Video

The self-play video is an MP4 file stored at:

backend/games/self_play_YYYYMMDD_HHMMSS.mp4

The timestamp in the filename is derived from UTC.

## Transcript

The transcript is a generated UTF-8 text artifact. Its destination is supplied by the application; no destination path is specified here.

The transcript is assembled in received order from matching confirmed session/ply observations and backend-produced analysis frames. It includes timestamped commentary in `[MM:SS]` form, the analysis WHY text, centipawn evaluation components, and up to three move alternatives in the order supplied.

The centipawn evaluation components are `material_cp`, `piece_square_cp`, `pawn_structure_cp`, `king_safety_cp`, `mobility_cp`, and `total_cp`. Each move alternative contains a move and its `score_cp`.

The transcript includes YouTube chapter markers beginning at `00:00`.
