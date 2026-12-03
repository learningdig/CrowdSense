"""Pydantic schemas for venue configuration and 3x3 grid zone generation."""

from __future__ import annotations

from collections import deque
from typing import Literal, Protocol, Sequence

from pydantic import BaseModel, Field, field_validator, model_validator

Point2D = tuple[float, float]
NodeType = Literal["gate", "junction", "destination"]
EdgeKind = Literal["corridor", "door", "stairs_up", "stairs_down"]
USER_CLASSES: tuple[str, ...] = ("public", "staff", "accessible")


class _HasId(Protocol):
    id: str


def _polygon_area(points: Sequence[Point2D]) -> float:
    """Compute unsigned polygon area using the shoelace formula."""
    total = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return abs(total) * 0.5


def _check_unique_ids(items: Sequence[_HasId], label: str) -> set[str]:
    """Verify item IDs are unique and return the set of IDs."""
    seen: set[str] = set()
    for item in items:
        if item.id in seen:
            raise ValueError(f"Duplicate {label} id: {item.id!r}")
        seen.add(item.id)
    return seen


def _check_graph_connected(node_ids: set[str], edges: Sequence[EdgeConfig]) -> None:
    """Verify the venue graph forms a single weakly connected component."""
    adjacency: dict[str, set[str]] = {nid: set() for nid in node_ids}
    for edge in edges:
        adjacency[edge.u].add(edge.v)
        adjacency[edge.v].add(edge.u)

    start = next(iter(node_ids))
    visited: set[str] = {start}
    queue: deque[str] = deque([start])
    while queue:
        current = queue.popleft()
        for neighbor in adjacency[current]:
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)

    if len(visited) != len(node_ids):
        missing = sorted(node_ids - visited)
        raise ValueError(f"Venue graph is disconnected; unreachable nodes from {start!r}: {missing}")


class CameraConfig(BaseModel):
    """Camera stream configuration."""

    id: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    frame_size: tuple[int, int]
    step_seconds: float = Field(default=1.0, gt=0)

    @field_validator("frame_size")
    @classmethod
    def _validate_frame_size(cls, value: tuple[int, int]) -> tuple[int, int]:
        width, height = value
        if width <= 0 or height <= 0:
            raise ValueError("frame_size dimensions must both be > 0")
        return value


class ZoneConfig(BaseModel):
    """Monitored venue zone mapped to a camera polygon and floor-map polygon."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    camera_id: str = Field(..., min_length=1)
    polygon_px: list[Point2D] = Field(..., min_length=3)
    area_m2: float = Field(..., gt=0)
    map_polygon: list[Point2D] = Field(..., min_length=3)

    @field_validator("polygon_px", "map_polygon")
    @classmethod
    def _validate_polygon_non_degenerate(cls, points: list[Point2D]) -> list[Point2D]:
        if _polygon_area(points) <= 0.0:
            raise ValueError("Polygon must have non-zero area")
        return points

    def capacity(self, design_density_pm2: float) -> float:
        """Return zone person capacity C = area_m2 * design_density_pm2."""
        if design_density_pm2 <= 0:
            raise ValueError("design_density_pm2 must be > 0")
        return self.area_m2 * design_density_pm2


class NodeConfig(BaseModel):
    """Node in the venue routing graph."""

    id: str = Field(..., min_length=1)
    type: NodeType
    label: str = Field(..., min_length=1)
    x: float
    y: float


class EdgeConfig(BaseModel):
    """Traversable segment connecting two venue graph nodes."""

    id: str = Field(..., min_length=1)
    u: str = Field(..., min_length=1)
    v: str = Field(..., min_length=1)
    length_m: float = Field(..., gt=0)
    width_m: float = Field(..., gt=0)
    kind: EdgeKind
    zone_id: str | None = None
    one_way: bool = False
    access: list[str] = Field(default_factory=lambda: list(USER_CLASSES), min_length=1)
    closed: bool = False
    note: str = ""

    @field_validator("access")
    @classmethod
    def _validate_access_entries(cls, value: list[str]) -> list[str]:
        cleaned = [entry.strip() for entry in value]
        if any(not entry for entry in cleaned):
            raise ValueError("access entries must be non-empty strings")
        unknown = [entry for entry in cleaned if entry not in USER_CLASSES]
        if unknown:
            raise ValueError(
                f"Unknown access class(es) {unknown}; allowed values are {list(USER_CLASSES)}"
            )
        return cleaned

    @model_validator(mode="after")
    def _validate_no_self_loop(self) -> EdgeConfig:
        if self.u == self.v:
            raise ValueError(f"Edge {self.id!r} cannot be a self-loop ({self.u!r} -> {self.v!r})")
        return self


class VenueConfig(BaseModel):
    """Canonical venue configuration schema (SPEC section 4.1)."""

    venue_id: str = Field(..., min_length=1)
    design_density_pm2: float = Field(default=1.08, gt=0)
    cameras: list[CameraConfig] = Field(..., min_length=1)
    zones: list[ZoneConfig] = Field(..., min_length=1)
    nodes: list[NodeConfig] = Field(..., min_length=1)
    edges: list[EdgeConfig] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_references_and_connectivity(self) -> VenueConfig:
        camera_ids = _check_unique_ids(self.cameras, "camera")
        zone_ids = _check_unique_ids(self.zones, "zone")
        node_ids = _check_unique_ids(self.nodes, "node")
        _check_unique_ids(self.edges, "edge")

        cameras_by_id = {cam.id: cam for cam in self.cameras}
        self._validate_zones(camera_ids, cameras_by_id)
        self._validate_edges(zone_ids, node_ids)
        _check_graph_connected(node_ids, self.edges)
        return self

    def _validate_zones(self, camera_ids: set[str], cameras_by_id: dict[str, CameraConfig]) -> None:
        for zone in self.zones:
            if zone.camera_id not in camera_ids:
                raise ValueError(f"Zone {zone.id!r} references unknown camera {zone.camera_id!r}")
            frame_w, frame_h = cameras_by_id[zone.camera_id].frame_size
            for px, py in zone.polygon_px:
                if not (0 <= px <= frame_w and 0 <= py <= frame_h):
                    raise ValueError(
                        f"Zone {zone.id!r} polygon_px point ({px}, {py}) outside camera "
                        f"{zone.camera_id!r} bounds [0..{frame_w}, 0..{frame_h}]"
                    )

    def _validate_edges(self, zone_ids: set[str], node_ids: set[str]) -> None:
        seen_pairs: dict[frozenset[str], str] = {}
        for edge in self.edges:
            if edge.u not in node_ids:
                raise ValueError(f"Edge {edge.id!r} references unknown origin node {edge.u!r}")
            if edge.v not in node_ids:
                raise ValueError(f"Edge {edge.id!r} references unknown target node {edge.v!r}")
            if edge.zone_id is not None and edge.zone_id not in zone_ids:
                raise ValueError(f"Edge {edge.id!r} references unknown zone {edge.zone_id!r}")
            pair = frozenset((edge.u, edge.v))
            if pair in seen_pairs:
                first_id = seen_pairs[pair]
                raise ValueError(
                    f"Parallel or anti-parallel edges {first_id!r} and {edge.id!r} "
                    f"connect the same node pair ({edge.u!r}, {edge.v!r})"
                )
            seen_pairs[pair] = edge.id

    def get_camera(self, camera_id: str) -> CameraConfig:
        """Return camera config by ID."""
        for camera in self.cameras:
            if camera.id == camera_id:
                return camera
        raise KeyError(f"Unknown camera_id: {camera_id!r}")

    def get_zone(self, zone_id: str) -> ZoneConfig:
        """Return zone config by ID."""
        for zone in self.zones:
            if zone.id == zone_id:
                return zone
        raise KeyError(f"Unknown zone_id: {zone_id!r}")

    def zone_capacity(self, zone_id: str) -> float:
        """Return capacity C = area_m2 * design_density_pm2 for a zone."""
        return self.get_zone(zone_id).capacity(self.design_density_pm2)


def generate_grid_zones(
    camera: CameraConfig,
    rows: int = 3,
    cols: int = 3,
    total_area_m2: float = 90.0,
    map_bounds: tuple[float, float, float, float] = (0.0, 0.0, 30.0, 30.0),
    id_prefix: str | None = None,
    name_prefix: str = "Grid Zone",
) -> list[ZoneConfig]:
    """Partition a camera frame into a rows x cols grid of non-overlapping zones."""
    if rows < 1 or cols < 1:
        raise ValueError("rows and cols must be >= 1")
    if total_area_m2 <= 0:
        raise ValueError("total_area_m2 must be > 0")
    mx0, my0, mx1, my1 = map_bounds
    if mx1 <= mx0 or my1 <= my0:
        raise ValueError("map_bounds must satisfy x_max > x_min and y_max > y_min")

    width, height = camera.frame_size
    prefix = id_prefix or camera.id
    cell_area = total_area_m2 / (rows * cols)
    zones: list[ZoneConfig] = []

    for r in range(rows):
        y_top = round(r * height / rows, 2)
        y_bot = float(height) if r == rows - 1 else round((r + 1) * height / rows, 2)
        my_top = round(my0 + r * (my1 - my0) / rows, 4)
        my_bot = round(my1 if r == rows - 1 else my0 + (r + 1) * (my1 - my0) / rows, 4)
        for c in range(cols):
            x_left = round(c * width / cols, 2)
            x_right = float(width) if c == cols - 1 else round((c + 1) * width / cols, 2)
            mx_left = round(mx0 + c * (mx1 - mx0) / cols, 4)
            mx_right = round(mx1 if c == cols - 1 else mx0 + (c + 1) * (mx1 - mx0) / cols, 4)
            zones.append(
                ZoneConfig(
                    id=f"{prefix}_r{r}_c{c}",
                    name=f"{name_prefix} ({r + 1},{c + 1})",
                    camera_id=camera.id,
                    polygon_px=[(x_left, y_top), (x_right, y_top), (x_right, y_bot), (x_left, y_bot)],
                    area_m2=cell_area,
                    map_polygon=[(mx_left, my_top), (mx_right, my_top), (mx_right, my_bot), (mx_left, my_bot)],
                )
            )
    return zones
