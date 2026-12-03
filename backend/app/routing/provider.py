"""RoutingProvider implementation backed by M2 graph routing."""

from __future__ import annotations

from collections.abc import Mapping

from app.risk.recommendations import RouteOption
from app.routing.graph import ZoneState
from app.routing.params import RoutingParams
from app.routing.router import RouteCandidate, find_routes
from app.schemas.venue import VenueConfig


def _candidate_max_level(candidate: RouteCandidate) -> int:
    """Return max(max_level_now, max_level_forecast) handling optional forecast."""
    if candidate.max_level_forecast is not None:
        return max(candidate.max_level_now, candidate.max_level_forecast)
    return candidate.max_level_now


class GraphRoutingProvider:
    """Implements the M1 RoutingProvider Protocol using M2 find_routes."""

    def __init__(
        self,
        venue: VenueConfig,
        zone_states: Mapping[str, ZoneState] | None = None,
        params: RoutingParams | None = None,
    ) -> None:
        self._venue = venue
        self._zone_states = dict(zone_states or {})
        self._params = params or RoutingParams()
        self._edge_zone_map = {edge.id: edge.zone_id for edge in venue.edges}
        self._gates = [node.id for node in venue.nodes if node.type == "gate"]
        self._destinations = [node.id for node in venue.nodes if node.type == "destination"]

    def candidate_routes_avoiding(self, zone_id: str) -> list[RouteOption]:
        """Return best public routes per (gate, destination) excluding zone_id edges."""
        filtered_edges = [
            edge.model_copy(update={"closed": True}) if edge.zone_id == zone_id else edge
            for edge in self._venue.edges
        ]
        avoiding_venue = self._venue.model_copy(update={"edges": filtered_edges})
        options: list[RouteOption] = []

        for gate_id in self._gates:
            for dest_id in self._destinations:
                result = find_routes(
                    avoiding_venue,
                    gate_id,
                    dest_id,
                    user_class="public",
                    zone_states=self._zone_states,
                    k=1,
                    params=self._params,
                )
                if result.status == "ok" and result.candidates:
                    best = result.candidates[0]
                    options.append(
                        RouteOption(
                            origin=gate_id,
                            destination=dest_id,
                            nodes=best.nodes,
                            edges=best.edges,
                            length_m=best.length_m,
                            max_level=_candidate_max_level(best),
                            reasons=best.reasons,
                        )
                    )
        return options

    def gates_crossing_zone(self, zone_id: str) -> list[str]:
        """Return gates whose baseline shortest public route to any destination crosses zone_id."""
        crossing: list[str] = []
        for gate_id in self._gates:
            for dest_id in self._destinations:
                result = find_routes(
                    self._venue,
                    gate_id,
                    dest_id,
                    user_class="public",
                    zone_states=self._zone_states,
                    k=1,
                    params=self._params,
                )
                if result.baseline is None:
                    continue
                if any(self._edge_zone_map.get(eid) == zone_id for eid in result.baseline.edges):
                    crossing.append(gate_id)
                    break
        return crossing

    def gates_with_headroom(self, max_zone_level: int = 1) -> list[str]:
        """Return gates whose baseline and best routes to all destinations have max level <= limit."""
        headroom: list[str] = []
        for gate_id in self._gates:
            if not self._destinations:
                continue
            ok_for_all = True
            for dest_id in self._destinations:
                result = find_routes(
                    self._venue,
                    gate_id,
                    dest_id,
                    user_class="public",
                    zone_states=self._zone_states,
                    k=1,
                    params=self._params,
                )
                if result.status != "ok" or result.baseline is None or not result.candidates:
                    ok_for_all = False
                    break
                base_lvl = _candidate_max_level(result.baseline)
                best = result.candidates[0]
                best_lvl = _candidate_max_level(best)
                if base_lvl > max_zone_level or best_lvl > max_zone_level:
                    ok_for_all = False
                    break
            if ok_for_all:
                headroom.append(gate_id)
        return headroom
