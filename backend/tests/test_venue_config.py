"""Tests for venue configuration schema, 3x3 grid helper, and demo config."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import networkx as nx
import pytest
from pydantic import ValidationError
from shapely.geometry import Polygon

from app.config import DEFAULT_VENUE_CONFIG_PATH, load_venue_config
from app.schemas.venue import USER_CLASSES, CameraConfig, EdgeConfig, VenueConfig, generate_grid_zones


def _load_demo_raw() -> dict:
    return json.loads(Path(DEFAULT_VENUE_CONFIG_PATH).read_text(encoding="utf-8"))


def _minimal_valid_payload() -> dict:
    return {
        "venue_id": "test_venue",
        "design_density_pm2": 1.08,
        "cameras": [{"id": "cam1", "source": "clip.mp4", "frame_size": [900, 600], "step_seconds": 1.0}],
        "zones": [
            {
                "id": "z1",
                "name": "Zone 1",
                "camera_id": "cam1",
                "polygon_px": [[0, 0], [900, 0], [900, 600], [0, 600]],
                "area_m2": 50.0,
                "map_polygon": [[0, 0], [10, 0], [10, 5], [0, 5]],
            }
        ],
        "nodes": [
            {"id": "g1", "type": "gate", "label": "Gate 1", "x": 0.0, "y": 2.5},
            {"id": "d1", "type": "destination", "label": "Hall", "x": 10.0, "y": 2.5},
        ],
        "edges": [
            {
                "id": "e1",
                "u": "g1",
                "v": "d1",
                "length_m": 10.0,
                "width_m": 3.0,
                "kind": "corridor",
                "zone_id": "z1",
                "one_way": False,
                "access": ["public", "staff", "accessible"],
                "closed": False,
                "note": "",
            }
        ],
    }


def test_demo_venue_config_loads_and_meets_requirements() -> None:
    venue = load_venue_config(DEFAULT_VENUE_CONFIG_PATH)

    assert venue.venue_id == "demo_venue"
    assert len(venue.zones) == 6
    assert len(venue.nodes) == 12

    gates = [n for n in venue.nodes if n.type == "gate"]
    destinations = [n for n in venue.nodes if n.type == "destination"]
    assert len(gates) >= 3
    assert len(destinations) >= 2

    assert any(edge.one_way for edge in venue.edges)
    assert any(set(edge.access) != {"public", "staff", "accessible"} for edge in venue.edges)
    assert any(edge.zone_id is None for edge in venue.edges)

    assert venue.zone_capacity("z1") == pytest.approx(80.0 * 1.08)


def test_unknown_zone_reference_fails() -> None:
    payload = _minimal_valid_payload()
    payload["edges"][0]["zone_id"] = "missing_zone"

    with pytest.raises(ValidationError, match="unknown zone"):
        VenueConfig.model_validate(payload)


def test_null_zone_reference_is_allowed() -> None:
    payload = _minimal_valid_payload()
    payload["edges"][0]["zone_id"] = None

    venue = VenueConfig.model_validate(payload)
    assert venue.edges[0].zone_id is None


def test_unknown_node_reference_fails() -> None:
    payload = _minimal_valid_payload()
    payload["edges"][0]["v"] = "ghost_node"

    with pytest.raises(ValidationError, match="unknown target node"):
        VenueConfig.model_validate(payload)


def test_unknown_camera_reference_fails() -> None:
    payload = _minimal_valid_payload()
    payload["zones"][0]["camera_id"] = "cam_missing"

    with pytest.raises(ValidationError, match="unknown camera"):
        VenueConfig.model_validate(payload)


def test_disconnected_graph_fails() -> None:
    payload = _minimal_valid_payload()
    payload["nodes"].append({"id": "g2", "type": "gate", "label": "Isolated Gate", "x": 50.0, "y": 50.0})

    with pytest.raises(ValidationError, match="disconnected"):
        VenueConfig.model_validate(payload)


def test_disconnected_two_components_fails() -> None:
    payload = _minimal_valid_payload()
    payload["nodes"].extend(
        [
            {"id": "g2", "type": "gate", "label": "Gate 2", "x": 20.0, "y": 2.5},
            {"id": "d2", "type": "destination", "label": "Dest 2", "x": 30.0, "y": 2.5},
        ]
    )
    payload["edges"].append(
        {
            "id": "e2",
            "u": "g2",
            "v": "d2",
            "length_m": 10.0,
            "width_m": 3.0,
            "kind": "corridor",
            "zone_id": "z1",
        }
    )

    with pytest.raises(ValidationError, match="disconnected"):
        VenueConfig.model_validate(payload)


def test_self_loop_and_duplicate_ids_fail() -> None:
    payload = _minimal_valid_payload()
    payload["edges"][0]["v"] = "g1"
    with pytest.raises(ValidationError, match="self-loop"):
        VenueConfig.model_validate(payload)

    dup_payload = copy.deepcopy(_minimal_valid_payload())
    dup_payload["nodes"].append({"id": "g1", "type": "junction", "label": "Dup", "x": 1.0, "y": 1.0})
    with pytest.raises(ValidationError, match="Duplicate node id"):
        VenueConfig.model_validate(dup_payload)


def test_parallel_and_antiparallel_edges_fail() -> None:
    parallel = _minimal_valid_payload()
    parallel["edges"].append(
        {
            "id": "e_par",
            "u": "g1",
            "v": "d1",
            "length_m": 12.0,
            "width_m": 3.0,
            "kind": "corridor",
            "zone_id": "z1",
        }
    )
    with pytest.raises(ValidationError) as exc_par:
        VenueConfig.model_validate(parallel)
    assert "'e1'" in str(exc_par.value) and "'e_par'" in str(exc_par.value)

    antiparallel = _minimal_valid_payload()
    antiparallel["edges"].append(
        {
            "id": "e_anti",
            "u": "d1",
            "v": "g1",
            "length_m": 12.0,
            "width_m": 3.0,
            "kind": "corridor",
            "zone_id": "z1",
        }
    )
    with pytest.raises(ValidationError) as exc_anti:
        VenueConfig.model_validate(antiparallel)
    assert "'e1'" in str(exc_anti.value) and "'e_anti'" in str(exc_anti.value)


def test_polygon_outside_camera_bounds_or_degenerate_fails() -> None:
    payload = _minimal_valid_payload()
    payload["zones"][0]["polygon_px"] = [[0, 0], [950, 0], [950, 600], [0, 600]]
    with pytest.raises(ValidationError, match="outside camera"):
        VenueConfig.model_validate(payload)

    collinear = _minimal_valid_payload()
    collinear["zones"][0]["polygon_px"] = [[0, 0], [100, 0], [200, 0]]
    with pytest.raises(ValidationError, match="non-zero area"):
        VenueConfig.model_validate(collinear)


def test_invalid_node_type_or_edge_kind_fails() -> None:
    payload = _minimal_valid_payload()
    payload["nodes"][0]["type"] = "escalator"
    with pytest.raises(ValidationError):
        VenueConfig.model_validate(payload)

    payload2 = _minimal_valid_payload()
    payload2["edges"][0]["kind"] = "teleport"
    with pytest.raises(ValidationError):
        VenueConfig.model_validate(payload2)


def test_edge_access_validation() -> None:
    typo_payload = _minimal_valid_payload()
    typo_payload["edges"][0]["access"] = ["pubilc"]
    with pytest.raises(ValidationError, match="Unknown access class"):
        VenueConfig.model_validate(typo_payload)

    empty_payload = _minimal_valid_payload()
    empty_payload["edges"][0]["access"] = []
    with pytest.raises(ValidationError):
        VenueConfig.model_validate(empty_payload)

    for valid_access in (["public"], ["staff", "accessible"], list(USER_CLASSES)):
        edge = EdgeConfig(
            id="e_test",
            u="g1",
            v="d1",
            length_m=10.0,
            width_m=3.0,
            kind="corridor",
            access=valid_access,
        )
        assert edge.access == valid_access


def test_demo_venue_has_edge_disjoint_gate_to_destination_routes() -> None:
    venue = load_venue_config(DEFAULT_VENUE_CONFIG_PATH)
    graph = nx.DiGraph()
    for node in venue.nodes:
        graph.add_node(node.id)
    for edge in venue.edges:
        graph.add_edge(edge.u, edge.v)
        if not edge.one_way:
            graph.add_edge(edge.v, edge.u)

    gates = [node.id for node in venue.nodes if node.type == "gate"]
    destinations = [node.id for node in venue.nodes if node.type == "destination"]

    disjoint_found = False
    for gate_id in gates:
        for dest_id in destinations:
            if not nx.has_path(graph, gate_id, dest_id):
                continue
            paths = list(nx.edge_disjoint_paths(graph, gate_id, dest_id))
            if len(paths) >= 2:
                edge_sets = [set(zip(path, path[1:])) for path in paths[:2]]
                assert edge_sets[0].isdisjoint(edge_sets[1])
                disjoint_found = True
    assert disjoint_found


def test_generate_3x3_grid_zones_covers_frame_and_validates() -> None:
    camera = CameraConfig(id="camA", source="mot20-05", frame_size=(1654, 1080), step_seconds=1.0)
    zones = generate_grid_zones(camera, total_area_m2=180.0, map_bounds=(0.0, 0.0, 60.0, 30.0))

    assert len(zones) == 9
    assert len({z.id for z in zones}) == 9
    assert all(z.camera_id == "camA" for z in zones)
    assert sum(z.area_m2 for z in zones) == pytest.approx(180.0)

    polys_px = [Polygon(z.polygon_px) for z in zones]
    assert len(polys_px) == 9
    for i in range(len(polys_px)):
        for j in range(i + 1, len(polys_px)):
            assert polys_px[i].intersection(polys_px[j]).area == 0.0

    frame_area = camera.frame_size[0] * camera.frame_size[1]
    assert sum(p.area for p in polys_px) == pytest.approx(frame_area, rel=1e-9, abs=1e-6)

    polys_map = [Polygon(z.map_polygon) for z in zones]
    assert sum(p.area for p in polys_map) == pytest.approx(60.0 * 30.0, rel=1e-4)

    raw = _load_demo_raw()
    raw["zones"] = [z.model_dump() for z in zones]
    for edge in raw["edges"]:
        edge["zone_id"] = zones[0].id
    venue = VenueConfig.model_validate(raw)
    assert len(venue.zones) == 9


def test_generate_grid_zones_rejects_invalid_args() -> None:
    camera = CameraConfig(id="camA", source="mot20-05", frame_size=(100, 100))
    with pytest.raises(ValueError, match="rows and cols"):
        generate_grid_zones(camera, rows=0, cols=3)
    with pytest.raises(ValueError, match="total_area_m2"):
        generate_grid_zones(camera, total_area_m2=0.0)
    with pytest.raises(ValueError, match="map_bounds"):
        generate_grid_zones(camera, map_bounds=(10.0, 0.0, 5.0, 10.0))
