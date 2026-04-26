#!/usr/bin/env python3
import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

API_BASE = "https://api-v3.mbta.com"
EASTERN = ZoneInfo("America/New_York") if ZoneInfo else None
WORKSPACE_DIR = Path(__file__).resolve().parents[3]
CACHE_DIR = WORKSPACE_DIR / "state" / "mbta_cache"
STOP_CACHE_TTL = 12 * 60 * 60
ROUTE_CACHE_TTL = 24 * 60 * 60


def load_dotenv(paths: Optional[List[Path]] = None) -> None:
    for path in paths or []:
        if not path.exists():
            continue
        for raw_line in path.read_text().splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


load_dotenv([Path.cwd() / ".env", WORKSPACE_DIR / ".env"])


def normalize(text: str) -> str:
    text = text.lower()
    text = text.replace("&", " and ")
    text = text.replace("/", " ")
    text = re.sub(r"\b(station|stop|mbta|train|trains|bus|buses|line|lines)\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def pretty_dt(value: Optional[str]) -> Tuple[Optional[dt.datetime], str]:
    if not value:
        return None, "time unavailable"
    parsed = dt.datetime.fromisoformat(value)
    return parsed, parsed.astimezone(EASTERN).strftime("%-I:%M %p")


class MBTAClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        self._trip_stop_cache: Dict[Tuple[str, str], Optional[int]] = {}

    def _request(self, url: str) -> Dict[str, Any]:
        req = urllib.request.Request(url, headers={"x-api-key": self.api_key, "accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get(self, path: str, params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        query = urllib.parse.urlencode(params or {}, doseq=True)
        url = f"{API_BASE}{path}"
        if query:
            url = f"{url}?{query}"
        return self._request(url)

    def get_paginated(self, path: str, params: Optional[Dict[str, str]] = None, max_pages: int = 25) -> List[Dict[str, Any]]:
        query = urllib.parse.urlencode(params or {}, doseq=True)
        next_url = f"{API_BASE}{path}"
        if query:
            next_url = f"{next_url}?{query}"
        items: List[Dict[str, Any]] = []
        pages = 0
        while next_url and pages < max_pages:
            payload = self._request(next_url)
            items.extend(payload.get("data", []))
            next_link = payload.get("links", {}).get("next")
            next_url = urllib.parse.urljoin(f"{API_BASE}/", next_link) if next_link else None
            pages += 1
        return items

    def _cache_path(self, name: str) -> Path:
        return CACHE_DIR / f"{name}.json"

    def _load_cache(self, name: str, ttl_seconds: int) -> Optional[List[Dict[str, Any]]]:
        path = self._cache_path(name)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text())
        except Exception:
            return None
        if time.time() - payload.get("fetched_at", 0) > ttl_seconds:
            return None
        return payload.get("data")

    def _save_cache(self, name: str, data: List[Dict[str, Any]]) -> None:
        self._cache_path(name).write_text(json.dumps({"fetched_at": time.time(), "data": data}))

    @lru_cache(maxsize=1)
    def routes(self) -> List[Dict[str, Any]]:
        cached = self._load_cache("routes", ROUTE_CACHE_TTL)
        if cached is not None:
            return cached
        data = self.get_paginated("/routes", {"page[limit]": "100"})
        self._save_cache("routes", data)
        return data

    @lru_cache(maxsize=1)
    def stops(self) -> List[Dict[str, Any]]:
        cached = self._load_cache("stops", STOP_CACHE_TTL)
        if cached is not None:
            return cached
        data = self.get_paginated("/stops", {"page[limit]": "1000"}, max_pages=20)
        self._save_cache("stops", data)
        return data

    def predictions(self, stop_id: str, route_id: Optional[str] = None) -> Dict[str, Any]:
        params = {
            "filter[stop]": stop_id,
            "include": "route,stop,trip",
            "sort": "departure_time",
            "page[limit]": "50",
        }
        if route_id:
            params["filter[route]"] = route_id
        return self.get("/predictions", params)

    def schedules(self, stop_id: str, route_id: Optional[str] = None) -> Dict[str, Any]:
        now = dt.datetime.now(EASTERN)
        params = {
            "filter[stop]": stop_id,
            "filter[min_time]": now.strftime("%H:%M"),
            "include": "route,stop,trip",
            "sort": "time",
            "page[limit]": "50",
        }
        if route_id:
            params["filter[route]"] = route_id
        return self.get("/schedules", params)

    def alerts(self, route_id: Optional[str] = None, stop_id: Optional[str] = None) -> Dict[str, Any]:
        params = {
            "page[limit]": "10",
            "sort": "-updated_at",
        }
        if route_id:
            params["filter[route]"] = route_id
        if stop_id:
            params["filter[stop]"] = stop_id
        return self.get("/alerts", params)

    def routes_at_stop(self, stop_id: str) -> List[Dict[str, Any]]:
        return self.get("/routes", {"filter[stop]": stop_id, "page[limit]": "50"}).get("data", [])

    def stops_on_route(self, route_id: str) -> List[Dict[str, Any]]:
        return self.get("/stops", {"filter[route]": route_id, "page[limit]": "500"}).get("data", [])

    def trip_stop_sequence(self, trip_id: str, stop_id: str) -> Optional[int]:
        cache_key = (trip_id, stop_id)
        if cache_key in self._trip_stop_cache:
            return self._trip_stop_cache[cache_key]
        result = self.get(
            "/schedules",
            {"filter[trip]": trip_id, "filter[stop]": stop_id, "page[limit]": "1"},
        ).get("data", [])
        sequence = None
        if result:
            sequence = result[0].get("attributes", {}).get("stop_sequence")
        self._trip_stop_cache[cache_key] = sequence
        return sequence


class MBTAQuestionTool:
    def __init__(self, client: MBTAClient):
        self.client = client
        self.route_aliases = self._build_route_aliases(client.routes())

    def _build_route_aliases(self, routes: List[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
        aliases: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for route in routes:
            attrs = route.get("attributes", {})
            route_id = route.get("id", "")
            variants = {
                route_id,
                attrs.get("long_name", ""),
                attrs.get("short_name", ""),
                attrs.get("description", ""),
            }
            if route_id in {"Red", "Orange", "Blue", "Green", "Mattapan", "Silver"}:
                variants.add(f"{route_id} line")
            if route_id.startswith("Green-"):
                branch = route_id.split("-", 1)[1]
                variants.update({f"green {branch}", f"green line {branch}", f"green-{branch}"})
            if route_id.startswith("CR-"):
                variants.add(route_id.replace("CR-", "commuter rail "))
                variants.add(route_id.replace("CR-", ""))
            for variant in variants:
                key = normalize(variant)
                if key:
                    aliases[(key, route_id)] = route
        return sorted(((alias, route) for (alias, _), route in aliases.items()), key=lambda item: len(item[0]), reverse=True)

    def detect_intent(self, question: str) -> str:
        q = question.lower()
        if any(token in q for token in ["alert", "alerts", "delay", "delays", "disruption", "suspension", "service issue"]):
            return "alerts"
        if any(token in q for token in ["what stops", "which stops", "stations on", "stops on", "where does", "list stops"]):
            return "route_stops"
        if any(token in q for token in ["what routes", "what lines", "what trains", "what buses", "serve ", "go through", "goes through"]):
            return "routes_at_stop"
        return "departures"

    def match_route(self, question: str) -> Optional[Dict[str, Any]]:
        q = normalize(question)
        matches: List[Tuple[float, Dict[str, Any]]] = []
        for alias, route in self.route_aliases:
            if not alias:
                continue
            if re.search(rf"\b{re.escape(alias)}\b", q):
                return route
            ratio = difflib.SequenceMatcher(None, alias, q).ratio()
            if ratio > 0.75:
                matches.append((ratio, route))
        if matches:
            matches.sort(key=lambda item: item[0], reverse=True)
            return matches[0][1]
        return None

    def extract_stop_candidate(self, question: str, prepositions: List[str]) -> Optional[str]:
        q = re.sub(r"\s+", " ", question.strip())
        for prep in prepositions:
            pattern = rf"\b{prep}\s+(.+?)(?:\s+(?:to|toward|towards|heading|headed|for|on|with|right now|now|today)\b|[?.!,]|$)"
            match = re.search(pattern, q, flags=re.IGNORECASE)
            if match:
                candidate = match.group(1).strip(" ?!.,")
                if candidate:
                    return candidate
        return None

    def extract_entities(self, question: str) -> Dict[str, Optional[Dict[str, Any]]]:
        route = self.match_route(question)
        origin_candidate = self.extract_stop_candidate(question, ["from", "at"])
        destination_candidate = self.extract_stop_candidate(question, ["to", "toward", "towards"])
        origin = self.match_stop(origin_candidate) if origin_candidate else None
        destination = self.match_stop(destination_candidate) if destination_candidate else None
        if not origin and self.detect_intent(question) == "routes_at_stop":
            served_candidate = self.extract_stop_candidate(question, ["at", "through", "serve", "serves", "for"])
            origin = self.match_stop(served_candidate) if served_candidate else None
        return {"route": route, "origin": origin, "destination": destination}

    def match_stop(self, candidate: Optional[str]) -> Optional[Dict[str, Any]]:
        if not candidate:
            return None
        target = normalize(candidate)
        if not target:
            return None
        best: List[Tuple[float, Dict[str, Any]]] = []
        for stop in self.client.stops():
            attrs = stop.get("attributes", {})
            name = attrs.get("name", "")
            fingerprint = normalize(name)
            score = 0.0
            if target == fingerprint:
                score = 1.0
            elif target in fingerprint or fingerprint in target:
                score = 0.95
            else:
                score = difflib.SequenceMatcher(None, target, fingerprint).ratio()
            if attrs.get("location_type") == 1:
                score += 0.01
            best.append((score, stop))
        best.sort(key=lambda item: item[0], reverse=True)
        if not best or best[0][0] < 0.72:
            return None
        return best[0][1]

    def summarize_route(self, route: Dict[str, Any]) -> str:
        attrs = route.get("attributes", {})
        route_id = route.get("id", "")
        short_name = attrs.get("short_name") or ""
        long_name = attrs.get("long_name") or ""
        if route_id in {"Red", "Orange", "Blue", "Green", "Mattapan", "Silver"}:
            return f"{route_id} Line"
        if route_id.startswith("Green-"):
            return f"Green Line {route_id.split('-', 1)[1]} branch"
        if short_name and long_name and short_name != long_name:
            return f"{short_name} ({long_name})"
        return short_name or long_name or route_id

    def included_map(self, payload: Dict[str, Any]) -> Dict[Tuple[str, str], Dict[str, Any]]:
        return {(item.get("type"), item.get("id")): item for item in payload.get("included", [])}

    def format_departures(self, question: str, origin: Dict[str, Any], route: Optional[Dict[str, Any]], destination: Optional[Dict[str, Any]]) -> str:
        origin_name = origin.get("attributes", {}).get("name", origin.get("id"))
        route_id = route.get("id") if route else None
        route_label = self.summarize_route(route) if route else "MBTA service"
        payload = self.client.predictions(origin.get("id"), route_id=route_id)
        source = "real-time predictions"
        items = payload.get("data", [])
        if not items:
            payload = self.client.schedules(origin.get("id"), route_id=route_id)
            source = "scheduled times"
            items = payload.get("data", [])
        included = self.included_map(payload)
        destination_name = destination.get("attributes", {}).get("name") if destination else None
        rows = []
        for item in items:
            attrs = item.get("attributes", {})
            rels = item.get("relationships", {})
            route_ref = rels.get("route", {}).get("data") or {}
            stop_ref = rels.get("stop", {}).get("data") or {}
            trip_ref = rels.get("trip", {}).get("data") or {}
            route_obj = included.get(("route", route_ref.get("id")))
            stop_obj = included.get(("stop", stop_ref.get("id")))
            trip_obj = included.get(("trip", trip_ref.get("id")))
            trip_id = trip_ref.get("id")
            stop_sequence = attrs.get("stop_sequence")
            if destination and trip_id:
                dest_sequence = self.client.trip_stop_sequence(trip_id, destination.get("id"))
                if dest_sequence is None or (stop_sequence is not None and dest_sequence <= stop_sequence):
                    continue
            route_label_for_row = self.summarize_route(route_obj) if route_obj else route_label
            when_dt, when_text = pretty_dt(attrs.get("departure_time") or attrs.get("arrival_time"))
            headsign = (
                attrs.get("trip_headsign")
                or (trip_obj or {}).get("attributes", {}).get("headsign")
                or attrs.get("stop_headsign")
                or "destination unavailable"
            )
            platform_code = (stop_obj or {}).get("attributes", {}).get("platform_code")
            platform_name = (stop_obj or {}).get("attributes", {}).get("platform_name")
            platform = None
            if platform_code:
                platform = f"platform {platform_code}"
            elif platform_name:
                platform = f"sign {platform_name}"
            status = attrs.get("status")
            rows.append(
                {
                    "when_dt": when_dt,
                    "when_text": when_text,
                    "route": route_label_for_row,
                    "headsign": headsign,
                    "platform": platform,
                    "status": status,
                }
            )
        rows = [row for row in rows if row["when_dt"] is None or row["when_dt"] >= dt.datetime.now(row["when_dt"].tzinfo)]
        rows.sort(key=lambda row: row["when_dt"] or dt.datetime.max.replace(tzinfo=EASTERN))
        rows = rows[:5]
        if not rows:
            if destination_name:
                return f"I couldn't find any upcoming {route_label} trips from {origin_name} that continue to {destination_name}."
            if route:
                return f"I couldn't find any upcoming {route_label} departures from {origin_name}."
            return f"I couldn't find upcoming departures from {origin_name}."
        heading = f"Next departures from {origin_name}"
        if route:
            heading += f" for {route_label}"
        if destination_name:
            heading += f" toward {destination_name}"
        lines = [heading + ":"]
        for row in rows:
            extras = []
            if row["platform"]:
                extras.append(row["platform"])
            if row["status"]:
                extras.append(row["status"])
            suffix = f" ({'; '.join(extras)})" if extras else ""
            lines.append(f"- {row['when_text']} — {row['route']} toward {row['headsign']}{suffix}")
        lines.append(f"Source: {source}.")
        return "\n".join(lines)

    def format_alerts(self, route: Optional[Dict[str, Any]], stop: Optional[Dict[str, Any]]) -> str:
        payload = self.client.alerts(route_id=(route or {}).get("id"), stop_id=(stop or {}).get("id"))
        alerts = payload.get("data", [])[:5]
        if not alerts:
            scope = self.summarize_route(route) if route else stop.get("attributes", {}).get("name") if stop else "the requested service"
            return f"I couldn't find active alerts for {scope}."
        lines = ["Active MBTA alerts:"]
        for alert in alerts:
            attrs = alert.get("attributes", {})
            header = attrs.get("header") or attrs.get("short_header") or attrs.get("service_effect") or "Alert"
            effect = attrs.get("effect")
            severity = attrs.get("severity")
            extras = []
            if effect:
                extras.append(effect.lower().replace("_", " "))
            if severity is not None:
                extras.append(f"severity {severity}")
            suffix = f" ({', '.join(extras)})" if extras else ""
            lines.append(f"- {header}{suffix}")
        return "\n".join(lines)

    def format_route_stops(self, route: Dict[str, Any]) -> str:
        stops = self.client.stops_on_route(route.get("id"))
        unique_names = []
        seen = set()
        for stop in stops:
            name = stop.get("attributes", {}).get("name")
            if name and name not in seen:
                seen.add(name)
                unique_names.append(name)
        if not unique_names:
            return f"I couldn't find stops for {self.summarize_route(route)}."
        preview = ", ".join(unique_names[:20])
        if len(unique_names) > 20:
            preview += ", ..."
        return f"Stops on {self.summarize_route(route)}: {preview}"

    def format_routes_at_stop(self, stop: Dict[str, Any]) -> str:
        stop_name = stop.get("attributes", {}).get("name", stop.get("id"))
        routes = self.client.routes_at_stop(stop.get("id"))
        if not routes:
            return f"I couldn't find any routes serving {stop_name}."
        labels = sorted({self.summarize_route(route) for route in routes})
        return f"Routes serving {stop_name}: {', '.join(labels)}"

    def answer(self, question: str) -> str:
        intent = self.detect_intent(question)
        entities = self.extract_entities(question)
        route = entities["route"]
        origin = entities["origin"]
        destination = entities["destination"]
        if intent == "alerts":
            return self.format_alerts(route, origin)
        if intent == "route_stops":
            if not route:
                return "I couldn't tell which route you meant. Try something like: 'What stops are on the Red Line?'"
            return self.format_route_stops(route)
        if intent == "routes_at_stop":
            if not origin:
                return "I couldn't tell which stop you meant. Try something like: 'What routes serve South Station?'"
            return self.format_routes_at_stop(origin)
        if not origin:
            return "I couldn't tell which stop you meant. Try something like: 'When is the next Red Line train from Park Street to Alewife?'"
        return self.format_departures(question, origin, route, destination)


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask natural-language questions about MBTA service.")
    parser.add_argument("question", nargs="+", help="Natural-language MBTA question")
    args = parser.parse_args()
    api_key = os.environ.get("MBTA_API_KEY")
    if not api_key:
        print("MBTA_API_KEY is not set. Put it in .env or export it in your shell.", file=sys.stderr)
        return 1
    tool = MBTAQuestionTool(MBTAClient(api_key))
    question = " ".join(args.question).strip()
    try:
        print(tool.answer(question))
        return 0
    except urllib.error.HTTPError as exc:
        print(f"MBTA API error: HTTP {exc.code}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Tool error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
