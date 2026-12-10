import * as React from "react";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import type { RootState, ThreeEvent } from "@react-three/fiber";
import { ChessJsDisplayMirror } from "../../chess/ChessJsDisplayMirror";
import { PromotionDialog } from "./PromotionDialog";
import type { ConfirmedGameClientProjection } from "../../types/clientRuntime";
import type {
  ChessColor,
  ChessMove,
  PromotionPiece,
} from "../../types/domain";
import "../../styles/application.css";
import type { Move, Square } from "chess.js";
import * as THREE from "three";

type ThreeDimensionalBoardProps = {
  confirmedGame: ConfirmedGameClientProjection;
  orientation: ChessColor;
  onMoveIntent: (move: ChessMove) => void;
  interactionDisabled?: boolean;
};

type ChessPieceSymbol = "p" | "n" | "b" | "r" | "q" | "k";

type BoardPiece = {
  square: Square;
  color: ChessColor;
  type: ChessPieceSymbol;
};

type PieceLocation = {
  square: Square;
  color: "w" | "b";
  type: ChessPieceSymbol;
};

const FILES = "abcdefgh";
const LIGHT_SQUARE = "#eed8b5";
const DARK_SQUARE = "#ab7a53";
const DEFAULT_CAMERA_POSITION = [6.8, 8.8, 7.2] as const;

function isChessSquare(value: string): value is Square {
  return /^[a-h][1-8]$/.test(value);
}

function confirmedSquare(value: string): Square {
  if (!isChessSquare(value)) {
    throw new TypeError(`Invalid confirmed chess square: ${value}`);
  }

  return value;
}

function toChessColor(color: "w" | "b"): ChessColor {
  return color === "w" ? "white" : "black";
}

function boardPosition(
  square: Square,
  orientation: ChessColor,
): [number, number, number] {
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square.charAt(1)) - 1;
  const displayedFile = orientation === "white" ? file : 7 - file;
  const displayedRank = orientation === "white" ? rank : 7 - rank;

  return [displayedFile - 3.5, 0.015, 3.5 - displayedRank];
}

function mapScenePointerToSquare(
  event: ThreeEvent<PointerEvent>,
  orientation: ChessColor,
): Square | null {
  const displayedFile = Math.round(event.point.x + 3.5);
  const displayedRank = Math.round(3.5 - event.point.z);

  if (
    displayedFile < 0 ||
    displayedFile > 7 ||
    displayedRank < 0 ||
    displayedRank > 7
  ) {
    return null;
  }

  const file = orientation === "white" ? displayedFile : 7 - displayedFile;
  const rank = orientation === "white" ? displayedRank : 7 - displayedRank;
  const square = `${FILES[file]}${rank + 1}`;

  return isChessSquare(square) ? square : null;
}

function deriveAnimatedOrigins(
  previous: ConfirmedGameClientProjection,
  current: ConfirmedGameClientProjection,
  mirror: ChessJsDisplayMirror,
): Map<Square, Square> {
  const origins = new Map<Square, Square>();
  const lastMove = current.lastMove;

  if (
    previous.sessionId !== current.sessionId ||
    previous.ply + 1 !== current.ply ||
    lastMove === null
  ) {
    return origins;
  }

  const previousPosition = mirror.rebuildFromFen(previous.fen);
  const currentPosition = mirror.rebuildFromFen(current.fen);
  const fromSquare = confirmedSquare(lastMove.fromSquare);
  const toSquare = confirmedSquare(lastMove.toSquare);
  const removed: PieceLocation[] = [];
  const added: PieceLocation[] = [];

  for (const file of FILES) {
    for (let rank = 1; rank <= 8; rank += 1) {
      const square = confirmedSquare(`${file}${rank}`);
      const previousPiece = previousPosition.get(square);
      const currentPiece = currentPosition.get(square);

      if (
        previousPiece !== undefined &&
        (currentPiece === undefined ||
          previousPiece.color !== currentPiece.color ||
          previousPiece.type !== currentPiece.type)
      ) {
        removed.push({
          square,
          color: previousPiece.color,
          type: previousPiece.type,
        });
      }

      if (
        currentPiece !== undefined &&
        (previousPiece === undefined ||
          previousPiece.color !== currentPiece.color ||
          previousPiece.type !== currentPiece.type)
      ) {
        added.push({
          square,
          color: currentPiece.color,
          type: currentPiece.type,
        });
      }
    }
  }

  const primaryOriginIndex = removed.findIndex(
    (piece) => piece.square === fromSquare,
  );
  const arrivingPiece = currentPosition.get(toSquare);

  if (primaryOriginIndex !== -1 && arrivingPiece !== undefined) {
    const primaryOrigin = removed[primaryOriginIndex];

    if (primaryOrigin !== undefined) {
      origins.set(toSquare, fromSquare);
      removed.splice(primaryOriginIndex, 1);
    }
  }

  for (const arrival of added) {
    if (arrival.square === toSquare && origins.has(toSquare)) {
      continue;
    }

    const matchingOriginIndex = removed.findIndex(
      (origin) =>
        origin.color === arrival.color && origin.type === arrival.type,
    );

    if (matchingOriginIndex !== -1) {
      const matchingOrigin = removed[matchingOriginIndex];

      if (matchingOrigin !== undefined) {
        origins.set(arrival.square, matchingOrigin.square);
        removed.splice(matchingOriginIndex, 1);
      }
    }
  }

  return origins;
}

function SquareTile({
  square,
  orientation,
  selected,
  isLastMove,
  isChecked,
  isLegalTarget,
  isCaptureTarget,
  onPointerUp,
}: {
  square: Square;
  orientation: ChessColor;
  selected: boolean;
  isLastMove: boolean;
  isChecked: boolean;
  isLegalTarget: boolean;
  isCaptureTarget: boolean;
  onPointerUp: (event: ThreeEvent<PointerEvent>) => void;
}): React.JSX.Element {
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square.charAt(1)) - 1;
  const [x, , z] = boardPosition(square, orientation);
  const isLight = (file + rank) % 2 === 1;

  return (
    <group position={[x, 0.008, z]}>
      <mesh
        rotation={[-Math.PI / 2, 0, 0]}
        receiveShadow
        onPointerUp={onPointerUp}
      >
        <planeGeometry args={[1, 1]} />
        <meshStandardMaterial
          color={isLight ? LIGHT_SQUARE : DARK_SQUARE}
          roughness={0.76}
        />
      </mesh>

      {(selected || isLastMove) && (
        <mesh
          position={[0, 0.006, 0]}
          rotation={[-Math.PI / 2, 0, 0]}
          raycast={() => null}
        >
          <planeGeometry args={[1, 1]} />
          <meshBasicMaterial
            color={selected ? "#dfc28b" : "#d4b65d"}
            transparent
            opacity={selected ? 0.4 : 0.3}
            depthWrite={false}
          />
        </mesh>
      )}

      {isLegalTarget &&
        (isCaptureTarget ? (
          <mesh position={[0, 0.045, 0]} raycast={() => null}>
            <torusGeometry args={[0.39, 0.045, 8, 32]} />
            <meshBasicMaterial color="#496553" transparent opacity={0.9} />
          </mesh>
        ) : (
          <mesh position={[0, 0.045, 0]} raycast={() => null}>
            <cylinderGeometry args={[0.12, 0.12, 0.035, 24]} />
            <meshBasicMaterial color="#496553" transparent opacity={0.82} />
          </mesh>
        ))}

      {isChecked && (
        <mesh
          position={[0, 0.055, 0]}
          rotation={[Math.PI / 2, 0, 0]}
          raycast={() => null}
        >
          <torusGeometry args={[0.34, 0.055, 8, 32]} />
          <meshBasicMaterial color="#a63f35" />
        </mesh>
      )}
    </group>
  );
}

function StauntonPiece({
  type,
  color,
  onPointerUp,
}: {
  type: ChessPieceSymbol;
  color: ChessColor;
  onPointerUp: (event: ThreeEvent<PointerEvent>) => void;
}): React.JSX.Element {
  const materialColor = color === "white" ? "#f1ead8" : "#202020";
  const horseGeometry = useMemo(() => {
    const shape = new THREE.Shape();
    shape.moveTo(-0.2, 0.02);
    shape.lineTo(0.18, 0.02);
    shape.lineTo(0.1, 0.19);
    shape.lineTo(0.28, 0.39);
    shape.lineTo(0.17, 0.57);
    shape.lineTo(0.03, 0.49);
    shape.lineTo(-0.04, 0.34);
    shape.lineTo(-0.19, 0.24);
    shape.closePath();

    return new THREE.ExtrudeGeometry(shape, {
      depth: 0.13,
      bevelEnabled: true,
      bevelSegments: 2,
      steps: 1,
      bevelSize: 0.035,
      bevelThickness: 0.035,
    });
  }, []);

  useEffect(() => () => horseGeometry.dispose(), [horseGeometry]);

  return (
    <group
      onPointerUp={(event) => {
        event.stopPropagation();
        onPointerUp(event);
      }}
      rotation={[0, color === "white" ? 0 : Math.PI, 0]}
    >
      <mesh position={[0, 0.075, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.27, 0.34, 0.12, 32]} />
        <meshStandardMaterial
          color={materialColor}
          metalness={0.16}
          roughness={0.32}
        />
      </mesh>

      {type === "p" && (
        <>
          <mesh position={[0, 0.235, 0]} castShadow>
            <cylinderGeometry args={[0.14, 0.2, 0.22, 24]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.43, 0]} castShadow>
            <sphereGeometry args={[0.145, 24, 20]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
        </>
      )}

      {type === "n" && (
        <>
          <mesh position={[0, 0.22, 0]} castShadow>
            <cylinderGeometry args={[0.16, 0.22, 0.2, 24]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh
            geometry={horseGeometry}
            position={[-0.02, 0.23, -0.065]}
            castShadow
          >
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
        </>
      )}

      {type === "b" && (
        <>
          <mesh position={[0, 0.36, 0]} castShadow>
            <coneGeometry args={[0.27, 0.48, 32]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.67, 0]} castShadow>
            <sphereGeometry args={[0.105, 20, 18]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.79, 0]} castShadow>
            <sphereGeometry args={[0.045, 16, 14]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
        </>
      )}

      {type === "r" && (
        <>
          <mesh position={[0, 0.34, 0]} castShadow>
            <cylinderGeometry args={[0.22, 0.28, 0.43, 28]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.59, 0]} castShadow>
            <cylinderGeometry args={[0.3, 0.3, 0.1, 28]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          {[
            [-0.19, 0.69, -0.19],
            [0.19, 0.69, -0.19],
            [-0.19, 0.69, 0.19],
            [0.19, 0.69, 0.19],
          ].map(([x, y, z]) => (
            <mesh
              key={`${x}-${y}-${z}`}
              position={[x, y, z]}
              castShadow
            >
              <boxGeometry args={[0.13, 0.11, 0.13]} />
              <meshStandardMaterial color={materialColor} roughness={0.32} />
            </mesh>
          ))}
        </>
      )}

      {type === "q" && (
        <>
          <mesh position={[0, 0.38, 0]} castShadow>
            <coneGeometry args={[0.28, 0.5, 32]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.68, 0]} castShadow>
            <torusGeometry args={[0.2, 0.045, 10, 28]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          {[
            [-0.16, 0.79, 0],
            [0.16, 0.79, 0],
            [0, 0.79, -0.16],
            [0, 0.79, 0.16],
            [0, 0.87, 0],
          ].map(([x, y, z]) => (
            <mesh
              key={`${x}-${y}-${z}`}
              position={[x, y, z]}
              castShadow
            >
              <sphereGeometry args={[0.065, 16, 14]} />
              <meshStandardMaterial color={materialColor} roughness={0.32} />
            </mesh>
          ))}
        </>
      )}

      {type === "k" && (
        <>
          <mesh position={[0, 0.38, 0]} castShadow>
            <coneGeometry args={[0.27, 0.5, 32]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.69, 0]} castShadow>
            <sphereGeometry args={[0.09, 18, 16]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.88, 0]} castShadow>
            <boxGeometry args={[0.075, 0.32, 0.075]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
          <mesh position={[0, 0.91, 0]} castShadow>
            <boxGeometry args={[0.25, 0.075, 0.075]} />
            <meshStandardMaterial color={materialColor} roughness={0.32} />
          </mesh>
        </>
      )}
    </group>
  );
}

function AnimatedPiece({
  piece,
  orientation,
  animateFrom,
  animationKey,
  onPointerUp,
}: {
  piece: BoardPiece;
  orientation: ChessColor;
  animateFrom: Square | undefined;
  animationKey: string;
  onPointerUp: (event: ThreeEvent<PointerEvent>) => void;
}): React.JSX.Element {
  const groupRef = useRef<THREE.Group>(null);
  const animationRef = useRef<{
    from: THREE.Vector3;
    to: THREE.Vector3;
    elapsed: number;
  } | null>(null);
  const [targetX, targetY, targetZ] = boardPosition(piece.square, orientation);
  const [originX, originY, originZ] = boardPosition(
    animateFrom ?? piece.square,
    orientation,
  );

  useLayoutEffect(() => {
    const group = groupRef.current;

    if (group === null) {
      return;
    }

    const from = new THREE.Vector3(originX, originY, originZ);
    const to = new THREE.Vector3(targetX, targetY, targetZ);

    if (animateFrom === undefined) {
      group.position.copy(to);
      animationRef.current = null;
      return;
    }

    group.position.copy(from);
    animationRef.current = { from, to, elapsed: 0 };
  }, [
    animateFrom,
    animationKey,
    originX,
    originY,
    originZ,
    targetX,
    targetY,
    targetZ,
  ]);

  // Frame updates move scene meshes only; the confirmed projection remains the rendered position source.
  useFrame((_state: RootState, delta: number) => {
    const group = groupRef.current;
    const animation = animationRef.current;

    if (group === null || animation === null) {
      return;
    }

    animation.elapsed += delta;
    const progress = Math.min(animation.elapsed / 0.42, 1);
    const easedProgress = 1 - (1 - progress) ** 3;

    group.position.set(
      animation.from.x +
        (animation.to.x - animation.from.x) * easedProgress,
      animation.from.y +
        (animation.to.y - animation.from.y) * easedProgress +
        Math.sin(progress * Math.PI) * 0.22,
      animation.from.z +
        (animation.to.z - animation.from.z) * easedProgress,
    );

    if (progress === 1) {
      group.position.copy(animation.to);
      animationRef.current = null;
    }
  });

  return (
    <group ref={groupRef}>
      <StauntonPiece
        type={piece.type}
        color={piece.color}
        onPointerUp={onPointerUp}
      />
    </group>
  );
}

function CameraController({ resetToken }: { resetToken: number }): React.JSX.Element {
  const { camera } = useThree();
  const controlsRef = useRef<React.ComponentRef<typeof OrbitControls>>(null);

  useEffect(() => {
    if (resetToken === 0) {
      return;
    }

    const controls = controlsRef.current;
    if (controls === null) {
      camera.position.set(...DEFAULT_CAMERA_POSITION);
      camera.lookAt(0, 0, 0);
      return;
    }

    // Clear pending OrbitControls damping before restoring the exact default view.
    const wasDampingEnabled = controls.enableDamping;
    controls.enableDamping = false;
    controls.reset();
    controls.object.position.set(...DEFAULT_CAMERA_POSITION);
    controls.target.set(0, 0, 0);
    controls.update();
    controls.enableDamping = wasDampingEnabled;
  }, [camera, resetToken]);

  return (
    <OrbitControls
      ref={controlsRef}
      makeDefault
      enablePan={false}
      enableDamping
      dampingFactor={0.08}
      minDistance={6}
      maxDistance={15}
      maxPolarAngle={Math.PI / 2.15}
    />
  );
}

export function ThreeDimensionalBoard({
  confirmedGame,
  orientation,
  onMoveIntent,
  interactionDisabled,
}: ThreeDimensionalBoardProps): React.JSX.Element {
  const displayMirror = useMemo(() => new ChessJsDisplayMirror(), []);
  const position = useMemo(
    () => displayMirror.rebuildFromFen(confirmedGame.fen),
    [confirmedGame.fen, displayMirror],
  );
  const [selectedSquare, setSelectedSquare] = useState<Square | null>(null);
  const [pendingPromotion, setPendingPromotion] = useState<ChessMove | null>(
    null,
  );
  const [cameraResetToken, setCameraResetToken] = useState(0);
  const [animatedOrigins, setAnimatedOrigins] = useState<
    ReadonlyMap<Square, Square>
  >(() => new Map());
  const pointerDownPositionsRef = useRef(
    new Map<number, { clientX: number; clientY: number }>(),
  );
  const previousSnapshotRef = useRef(confirmedGame);

  const gameIsActive = confirmedGame.status.kind === "active";
  const interactionIsDisabled =
    interactionDisabled === true || !gameIsActive;
  const selectedMoves = useMemo(
    () =>
      selectedSquare === null || interactionIsDisabled
        ? []
        : position.moves({ square: selectedSquare, verbose: true }),
    [interactionIsDisabled, position, selectedSquare],
  );
  const legalTargets = useMemo(
    () => new Set(selectedMoves.map((move) => move.to)),
    [selectedMoves],
  );
  const checkedKingSquare = useMemo(
    () => {
      if (!position.isCheck()) {
        return undefined;
      }

      const checkedColor = position.turn();
      return position
        .board()
        .flat()
        .find((piece) => piece?.type === "k" && piece.color === checkedColor)
        ?.square;
    },
    [position],
  );
  const pieces = useMemo<BoardPiece[]>(() => {
    const result: BoardPiece[] = [];

    position.board().forEach((row, rankIndex) => {
      row.forEach((piece, fileIndex) => {
        if (piece === null) {
          return;
        }

        result.push({
          square: confirmedSquare(
            `${String.fromCharCode(97 + fileIndex)}${8 - rankIndex}`,
          ),
          color: toChessColor(piece.color),
          type: piece.type,
        });
      });
    });

    return result;
  }, [position]);

  // Render from the supplied confirmed FEN and keep all chess.js queries display-only.
  function applyConfirmedPosition(
    next: ConfirmedGameClientProjection,
  ): void {
    const previous = previousSnapshotRef.current;
    const hasChanged =
      previous.sessionId !== next.sessionId ||
      previous.ply !== next.ply ||
      previous.fen !== next.fen;

    if (!hasChanged) {
      return;
    }

    setAnimatedOrigins(
      previous.sessionId === next.sessionId && previous.ply + 1 === next.ply
        ? deriveAnimatedOrigins(previous, next, displayMirror)
        : new Map(),
    );
    previousSnapshotRef.current = next;
  }

  useEffect(() => {
    applyConfirmedPosition(confirmedGame);
  }, [confirmedGame]);

  useLayoutEffect(() => {
    setSelectedSquare(null);
    setPendingPromotion(null);
  }, [confirmedGame.fen, confirmedGame.ply, confirmedGame.sessionId]);

  function rememberPointerDown(event: React.PointerEvent<HTMLDivElement>): void {
    pointerDownPositionsRef.current.set(event.pointerId, {
      clientX: event.clientX,
      clientY: event.clientY,
    });
  }

  function clearPointerDown(event: React.PointerEvent<HTMLDivElement>): void {
    pointerDownPositionsRef.current.delete(event.pointerId);
  }

  function clearPointerDownAfterDispatch(
    event: React.PointerEvent<HTMLDivElement>,
  ): void {
    const { pointerId } = event;
    window.setTimeout(
      () => pointerDownPositionsRef.current.delete(pointerId),
      0,
    );
  }

  // React Three Fiber reports movement distance for click events, not pointer-up events.
  function isCameraOnlyPointer(event: ThreeEvent<PointerEvent>): boolean {
    const pointerDown = pointerDownPositionsRef.current.get(event.pointerId);

    if (pointerDown === undefined) {
      return true;
    }

    return (
      Math.hypot(
        event.clientX - pointerDown.clientX,
        event.clientY - pointerDown.clientY,
      ) > 3
    );
  }

  // Map piece-mesh interaction through the shared displayed orientation and stage only the side-to-move piece.
  function selectPieceFromMesh(event: ThreeEvent<PointerEvent>): void {
    event.stopPropagation();

    if (isCameraOnlyPointer(event) || interactionIsDisabled || pendingPromotion) {
      return;
    }

    const square = mapScenePointerToSquare(event, orientation);
    if (square === null) {
      return;
    }

    const piece = position.get(square);
    if (piece === undefined || piece.color !== position.turn()) {
      if (selectedSquare !== null) {
        selectDestinationFromMesh(event);
      }
      return;
    }

    if (selectedSquare === square) {
      setSelectedSquare(null);
      return;
    }

    setSelectedSquare(square);
  }

  // A destination is considered only when its source is staged; position and history remain confirmed.
  function selectDestinationFromMesh(
    event: ThreeEvent<PointerEvent>,
  ): void {
    event.stopPropagation();

    if (isCameraOnlyPointer(event) || interactionIsDisabled || pendingPromotion) {
      return;
    }

    const destination = mapScenePointerToSquare(event, orientation);
    if (destination === null || selectedSquare === null) {
      return;
    }

    handleCompletedMove(selectedSquare, destination);
  }

  // Complete a move from display-only legal guidance and forward intent to the parent runtime path.
  function handleCompletedMove(source: string, target: string): void {
    if (interactionIsDisabled || pendingPromotion !== null) {
      return;
    }

    if (!isChessSquare(source) || !isChessSquare(target)) {
      return;
    }

    const candidates = position
      .moves({ square: source, verbose: true })
      .filter((move) => move.to === target);

    if (candidates.length === 0) {
      return;
    }

    setSelectedSquare(source);

    if (candidates.some((move) => move.promotion !== undefined)) {
      setPendingPromotion({
        fromSquare: source,
        toSquare: target,
      });
      return;
    }

    const candidate = candidates[0] as Move;
    const moveIntent: ChessMove = {
      fromSquare: candidate.from,
      toSquare: candidate.to,
    };

    setSelectedSquare(null);
    onMoveIntent(moveIntent);
  }

  // Attach the selected promotion code to the staged move and forward it without changing confirmed state.
  function completePromotion(move: ChessMove, piece: PromotionPiece): void {
    if (pendingPromotion === null) {
      return;
    }

    const completedMove: ChessMove = {
      fromSquare: move.fromSquare,
      toSquare: move.toSquare,
      promotion: piece,
    };

    setPendingPromotion(null);
    setSelectedSquare(null);
    onMoveIntent(completedMove);
  }

  // Restore the configured camera view without touching board selection or game state.
  function restoreDefaultCamera(): void {
    setCameraResetToken((token) => token + 1);
  }

  return (
    <section className="board-3d" aria-label="Three-dimensional chess board">
      <div
        className="board-3d__controls"
        role="group"
        aria-label="3D board controls"
      >
        <button
          type="button"
          className="board-3d__camera-control"
          aria-label="Default camera"
          title="Default camera"
          onClick={restoreDefaultCamera}
        >
          <span aria-hidden="true">⌂</span>
        </button>
      </div>

      <div
        className="board-3d__scene"
        onPointerDownCapture={rememberPointerDown}
        onPointerUpCapture={clearPointerDownAfterDispatch}
        onPointerCancelCapture={clearPointerDown}
      >
        <Canvas
          shadows
          dpr={[1, 2]}
          camera={{
            position: [...DEFAULT_CAMERA_POSITION],
            fov: 38,
          }}
        >
          <color attach="background" args={["#202820"]} />
          <ambientLight intensity={0.8} />
          <directionalLight
            position={[5, 10, 6]}
            intensity={2.1}
            castShadow
          />
          <directionalLight position={[-5, 6, -4]} intensity={0.45} />

          <mesh position={[0, -0.13, 0]} receiveShadow castShadow>
            <boxGeometry args={[8.24, 0.26, 8.24]} />
            <meshStandardMaterial
              color="#594332"
              roughness={0.82}
              metalness={0.04}
            />
          </mesh>

          {FILES.split("").flatMap((file) =>
            Array.from({ length: 8 }, (_, rankIndex) => {
              const square = confirmedSquare(`${file}${rankIndex + 1}`);
              const lastMove = confirmedGame.lastMove;

              return (
                <SquareTile
                  key={square}
                  square={square}
                  orientation={orientation}
                  selected={selectedSquare === square}
                  isLastMove={
                    lastMove !== null &&
                    (lastMove.fromSquare === square ||
                      lastMove.toSquare === square)
                  }
                  isChecked={checkedKingSquare === square}
                  isLegalTarget={legalTargets.has(square)}
                  isCaptureTarget={
                    legalTargets.has(square) &&
                    position.get(square) !== undefined
                  }
                  onPointerUp={selectDestinationFromMesh}
                />
              );
            }),
          )}

          {pieces.map((piece) => (
            <AnimatedPiece
              key={`${piece.color}-${piece.type}-${piece.square}`}
              piece={piece}
              orientation={orientation}
              animateFrom={animatedOrigins.get(piece.square)}
              animationKey={`${confirmedGame.sessionId}:${confirmedGame.ply}`}
              onPointerUp={selectPieceFromMesh}
            />
          ))}

          <mesh
            rotation={[-Math.PI / 2, 0, 0]}
            position={[0, -0.27, 0]}
            receiveShadow
          >
            <planeGeometry args={[80, 80]} />
            <meshStandardMaterial color="#354137" roughness={0.94} />
          </mesh>

          <CameraController resetToken={cameraResetToken} />
        </Canvas>
      </div>

      <p className="board-3d__hint">
        Drag to rotate the camera and scroll or pinch to zoom.
      </p>

      {pendingPromotion !== null && (
        <PromotionDialog
          stagedMove={pendingPromotion}
          choosePromotion={(piece) =>
            completePromotion(pendingPromotion, piece)
          }
        />
      )}
    </section>
  );
}

// 
