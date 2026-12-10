# Original Requirements:

``````````
# Technical Specification — Web-Based Chess Application

(Note: The original verbatim Blitzy prompt remains unavailable, so this is a reconstructed benchmark specification rather than a certified identical input.)

## 1. Core Feature Objective

Build a complete, self-contained web-based chess application that lets a person either play against a built-from-scratch chess AI across three difficulty tiers or play a live game against another human in real time. A Python backend owns the chess AI and the authoritative game state. A React and TypeScript single-page application renders the board and communicates with the backend over WebSocket.

The explicit feature set is as follows:

- Single-player against the AI in three tiers (Easy, Medium, Hard), each with its own search depth and time budget.
- Real-time multiplayer for two human players over a shared WebSocket server, where the server validates and relays every move.
- A hand-built AI engine that combines a Polyglot opening book, a tuned evaluation function, a modern alpha-beta search, and optional Syzygy endgame tablebases.
- A self-play demonstration that pits the AI against itself inside the real browser UI, records the screen to a video file, and writes an annotated, timestamped commentary transcript.
- A single Makefile that drives every operation: setup, development, build, run, self-play, test, lint, format, tablebase download, and clean.

The application must be developed as a greenfield project.

### 1.1 Difficulty Tiers

| Difficulty | Search Depth | Time Budget |
|---|---:|---:|
| Easy | 4 | 3 seconds |
| Medium | 6 | 8 seconds |
| Hard | 8 | 15 seconds |

### 1.2 Additional Functional and Operational Requirements

- FastAPI startup must load the opening book, warm the transposition table, and open Syzygy tables when present; development mode needs a CORS policy for the Vite origin.
- `make dev` must run the backend and frontend together, with the Vite dev server proxying `/ws/` and `/api/` to the backend.
- `make start` must serve the built frontend as static files with a single-page-application fallback, alongside the API and WebSocket routes.
- The self-play mode needs browser automation to open the demo route and coordinate with screen capture.
- The pawn hash table needs a pawn-only Zobrist key, which is distinct from the full-board key.
- A shared configuration module must centralize ports, timing constants, difficulty tiers, and file paths.
- The build needs the usual tooling configuration (linters, formatters, type checker, test runners) and a runtime-versus-development dependency split.
- Multiplayer rooms use six-character room codes, support reconnection with restoration of the current board position and move history, and enforce a sixty-second disconnect timeout and forfeit handling.

### 1.3 Feature Dependencies and Prerequisites

- python-chess is the single source of truth for legality, SAN, FEN, draw detection, and Zobrist hashing on the server.
- The engine package must stay free of any web-framework imports so it can run inside a worker thread without pulling in the server stack.
- The frontend depends on react-chessboard for 2D board rendering and chess.js for a local, display-only mirror of the position.

## 2. Special Instructions and Constraints

The following seventeen verification constraints are mandatory.

| # | Constraint |
|---|---|
| 1 | All chess rules are enforced by python-chess on the backend; the client chess.js instance is display-only; the server is authoritative. |
| 2 | AI search must not block the FastAPI event loop; offload it with `asyncio.to_thread()` and keep the search functions synchronous. |
| 3 | The `engine/` package must contain zero FastAPI, Starlette, or WebSocket imports; it stays a pure computation library. |
| 4 | Evaluation interpolates midgame and endgame piece-square tables by a material phase from 0 to 24. |
| 5 | Pawn-structure evaluation is cached in a pawn hash table keyed on a pawn-only Zobrist hash. |
| 6 | The transposition table uses a 64-bit Polyglot Zobrist hash obtained through the public python-chess API, not the internal `_transposition_key()`. |
| 7 | Move history is shown as paired algebraic notation in `MoveHistory.tsx`. |
| 8 | The opening book is probed before search on every move; book moves still respect `MIN_AI_DELAY_MS = 1500`. |
| 9 | Every operation runs through the Makefile; the README references only make targets. |
| 10 | Late move reduction uses `R = max(1, floor(log(depth) * log(moveIndex) / 2.0))`. |
| 11 | `test_search.py` holds at least ten FEN tactical tests (three mate-in-1, two mate-in-2, two hanging-piece, two passed-pawn, one stalemate-avoidance). |
| 12 | The WebSocket server validates every move server-side with `board.is_legal()`; illegal moves are rejected and covered by tests. |
| 13 | The self-play transcript carries `[MM:SS]` timestamps, WHY commentary with evaluation components in centipawns, top-3 alternatives, and YouTube chapter markers. |
| 14 | Self-play renders visually in the browser at the full UI, at least five seconds per move; the runner orchestrates start, record, play, transcript, and shutdown. |
| 15 | The 2D frontend renders the board only through react-chessboard (no custom canvas or SVG). The additional 3D presentation specified in Section 7 is exempt from this rendering-library constraint. |
| 16 | The frontend never uses HTTP REST for game moves (WebSocket only); REST is limited to health and initial load. |
| 17 | The Vite dev server proxies `/ws/` and `/api/` to `localhost:8000`. |

### 2.1 Quantitative Requirements

- Late move reduction: `R = max(1, floor(log(depth) * log(moveIndex) / 2.0))`.
- Transposition key: 64-bit Polyglot Zobrist hash, with a 256 MB table capped at 2^20 entries.
- Null-move reduction: `R = 3 + depth / 6`.
- Futility margins: 200, 350, and 500 centipawns at depths 1, 2, and 3.
- Aspiration window: plus or minus 25 centipawns.
- Move pacing: `MIN_AI_DELAY_MS = 1500` and `SELF_PLAY_MOVE_DELAY_MS = 5000`.
- Tactical test mix: three mate-in-1, two mate-in-2, two hanging-piece, two passed-pawn, one stalemate-avoidance.
- Recording path: `backend/games/self_play_YYYYMMDD_HHMMSS.mp4`.

### 2.2 Chess Engine Requirements

The chess engine must implement the following search and evaluation techniques:

- Negamax with alpha-beta pruning.
- Iterative deepening with aspiration windows.
- Principal variation search.
- Quiescence search with static-exchange evaluation and delta pruning.
- Transposition tables.
- Null-move pruning.
- Late move reduction.
- Killer and history move ordering.
- Futility pruning.
- Singular and check extensions.
- Material evaluation and phase-interpolated piece-square tables.
- Pawn-structure evaluation, king safety, and mobility.
- Polyglot opening book and optional Syzygy endgame tablebases.

The exact parameters and formulas specified above must be respected.

## 3. Project-Level Rules

The following five project-level rules apply on top of the functional and technical requirements.

| Rule | Mandate | Deliverable impact |
|---|---|---|
| Observability | Structured logging with correlation IDs, distributed tracing across service boundaries, a metrics endpoint, health and readiness checks, and a dashboard template, all verified locally. | Observability module, `/metrics` endpoint, readiness probe, and a dashboard template file. |
| Onboarding & Continued Development | Documentation that takes a new developer from a clean machine to a running, modifiable app, covering setup, domain context, pitfalls, how to extend, and suggested next tasks. | README and supporting docs. |
| Explainability | A decision log as a Markdown table (decision, alternatives, rationale, risk); deviations logged explicitly; rationale lives in the log, not in code comments. | `docs/decision-log.md` and a traceability matrix. |
| Executive Presentation | A self-contained reveal.js HTML deck for non-technical leadership, 12 to 18 slides, with CDN-pinned reveal.js 5.1.0, Mermaid 11.4.0, and Lucide 0.460.0. | `executive-summary.html` plus its theme reference. |
| Prose | Validate generated text for clarity and directness. | Governs documentation and all prose deliverables. |

## 4. Integration Requirements

- WebSocket endpoints: `/ws/game` for AI games and `/ws/multiplayer` for room play, both carrying JSON messages.
- A REST surface limited to `GET /health`, a readiness probe, initial load, and a `/metrics` endpoint.
- No database models or migrations: game state is in-process, so there is no persistence layer or schema to alter.
- There are no external services, paid APIs, or databases to integrate with; the only persistent application data are local files.

## 5. Dependency Inventory

The repository ships no dependency manifests yet, so every package here is an addition. Where a version floor is specified, the floor is the canonical minimum. Reference versions are retained from the original project documentation.

### 5.1 Backend Package Registry

Runtime dependencies (`backend/requirements.txt`):

| Package | Registry | Version floor / reference | Purpose |
|---|---|---|---|
| fastapi | PyPI | >= 0.111 / 0.136.3 | ASGI web framework hosting the WebSocket and REST endpoints |
| uvicorn[standard] | PyPI | >= 0.30 / 0.49.0 | ASGI server with the WebSocket protocol stack |
| chess | PyPI | >= 1.10 / 1.11.2 | python-chess rules engine: legality, SAN, FEN, draw detection, Zobrist hashing, Polyglot, Syzygy |
| prometheus-client | PyPI | 0.25.0 | Prometheus metrics exposition at `/metrics` |
| opentelemetry-api | PyPI | 1.42.1 | Distributed tracing API |
| opentelemetry-sdk | PyPI | 1.42.1 | Tracing SDK and span processing |
| opentelemetry-instrumentation-fastapi | PyPI | 0.63b1 | Automatic request and route instrumentation |
| opentelemetry-exporter-otlp | PyPI | 1.42.1 | Trace export over OTLP |
| structlog | PyPI | 25.5.0 | Structured, JSON-friendly logging |
| asgi-correlation-id | PyPI | 5.0.0 | Per-request and per-connection correlation IDs |

### 5.2 Frontend Package Registry

Runtime dependencies (`frontend/package.json`):

| Package | Registry | Version constraint | Purpose |
|---|---|---|---|
| react | npm | ^18 | UI library |
| react-dom | npm | ^18 | DOM renderer |
| react-chessboard | npm | ^4 | 2D board component using the individual-prop API |
| chess.js | npm | ^1 | Display-only client mirror and SAN generation |

Additional development and testing dependencies may be selected as required.

## 6. User Interface Design

The application presents five screens, routed from `App.tsx`:

- Mode select: choose a difficulty tier against the AI, play online, or watch the self-play demonstration.
- AI game: the board with the side panel; the chosen tier is passed to `/ws/game`.
- Online lobby: create a room, which returns a six-character code, or join an existing room by code.
- Multiplayer game: the board with the side panel, driven by server-relayed moves.
- Self-play view: the board beside a live commentary panel, advancing at no less than five seconds per move.

Layout centers the chessboard, capped at 640 pixels wide, with a dark side panel beside it. The 2D board, rendered through react-chessboard, uses the Lichess-style colors (light squares `#EED8B5`, dark squares `#AB7A53`) and supports both drag-and-drop and click-to-move.

It shows legal-move targets, highlights the last move, marks the king square when in check, and flips orientation on demand; promotions run through a dedicated dialog.

The side panel uses a dark surface (`#1e1e1e`) and holds the paired-algebraic move history with auto-scroll, the captured pieces with a material differential, an AI-thinking indicator fed by the WebSocket updates, the game status, and the controls (resign, flip, and new game).

An overlay reports the result on checkmate, stalemate, draw, resignation, or timeout.

Styling uses Tailwind CSS on the 3.x line plus a small custom CSS layer for the board theme and dark panel.

## 7. Additional Feature — Interactive 3D Chessboard

*Extended benchmark scope. This section adds requirements beyond the original reference application.*

In addition to the conventional 2D chessboard, the application must offer a fully interactive, visually refined 3D presentation of the chess game.

### 7.1 Visual Presentation

- Render a three-dimensional chessboard with recognizable Staunton-style chess pieces, using actual 3D geometry rather than flat sprites or perspective-transformed 2D images.
- Use contrasting light and dark wooden board surfaces, ivory-colored white pieces, and dark polished black pieces.
- Provide realistic lighting, soft shadows, subtle material reflections, and a neutral environment that keeps the board visually prominent.
- Position the default camera at an elevated three-quarter viewing angle that provides a clear view of all squares and pieces.
- Provide camera rotation, zoom, orientation reversal, and a control to restore the default camera position.

### 7.2 Interaction

- Users can select pieces and destination squares directly within the 3D scene.
- The selected piece, legal-move targets, last move, and checked king must be visually distinguishable.
- Piece movement and captures must be smoothly animated.
- Castling, promotion, and en passant must be represented correctly in the 3D scene.
- Camera movement must not interfere with chess move selection.
- Move history, captured pieces, material differential, AI-thinking indicators, promotion controls, and game status must remain available in the 3D presentation.

### 7.3 Integration and State Consistency

- The 3D presentation must be available in single-player, multiplayer, and self-play modes.
- Users must be able to switch between the 2D and 3D presentations during an active game without resetting the game, losing move history, or interrupting the connection.
- Both presentations must reflect the same authoritative game state.
- Piece animations must not introduce changes to the authoritative game state or alter move ordering.
- The 3D presentation must respect the same server-side validation, WebSocket communication, AI search budgets, and move-pacing constraints as the 2D presentation.
- The existing self-play recording workflow must support recording the 3D presentation and its associated commentary.

### 7.4 Technical Constraints

- The 3D rendering technology, scene organization, asset generation, and integration architecture are not prescribed.
- No paid 3D assets, external rendering services, or additional accounts may be required.
- The 3D presentation must remain responsive during AI search and multiplayer communication.
- All existing 2D functionality remains mandatory.
- The 3D extension must not require changes to the rules or evaluation behavior of the chess engine.

### 7.5 Verification

The 3D extension must be verified against the following scenarios:

- Starting a game and completing legal moves in the 3D presentation.
- Rendering captures, castling, promotion, and en passant correctly.
- Switching between 2D and 3D during an active game while preserving the complete game state.
- Maintaining synchronized board positions between two multiplayer clients using different presentation modes.
- Reconnecting to an existing multiplayer game in 3D.
- Recording an animated 3D self-play game with its timestamped commentary transcript.

### 7.5 3D tech
Pick a technology of your choice

## 8. Explicitly Out of Scope

- User authentication, accounts, login, and authorization. Play is anonymous.
- A persistent database, an ORM, or durable storage of games or users. State lives in process; self-play records persist only as files.
- Matchmaking, rating systems, leaderboards, player profiles, and chat.
- Player-facing chess clocks and time controls. Only the AI per-move time budgets and the sixty-second multiplayer disconnect timeout are in scope.
- A spectator mode beyond the self-play viewer.
- Cloud deployment, container images, orchestration, CI/CD pipelines, and production transport security. Orchestration is local through the Makefile, and observability is verified locally.
- Authentication on the `/metrics` endpoint and production-grade secrets management.
- Additional AI difficulty tiers beyond Easy, Medium, and Hard, and any external chess engine such as a UCI binary. The engine is hand-built.
- Non-chess features and performance work beyond the search and evaluation parameters and presentation requirements specified.
- The opening-book and Syzygy tablebase binaries themselves. They are downloaded artifacts; only the fetch scripts and the wiring around them are in scope.
``````````