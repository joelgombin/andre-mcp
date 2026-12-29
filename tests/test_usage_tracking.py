#!/usr/bin/env python3
"""
Tests du suivi d'usage persistant du serveur MCP.

Couvre :
1. Anonymisation du mcp-session-id (empreinte stable, non réversible).
2. Historique JSONL mensuel, sans argument ni contenu utilisateur.
3. Robustesse : une écriture impossible ne casse jamais un appel d'outil.
4. Désactivé par défaut (mode stdio : rien n'est écrit chez l'utilisateur).
5. Bout en bout HTTP : la session est comptée depuis l'en-tête mcp-session-id.
6. Rapport : appels, sessions distinctes, sondes et erreurs instantanées à part.

Indépendant de la base DuckDB.

Usage:
    uv run python tests/test_usage_tracking.py
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import andre_mcp.server as server_mod  # noqa: E402
from andre_mcp import usage  # noqa: E402


class TestResult:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.results = []

    def add(self, name: str, passed: bool, message: str = ""):
        if passed:
            self.passed += 1
        else:
            self.failed += 1
        self.results.append((name, "PASS" if passed else "FAIL", message))

    def print_summary(self) -> bool:
        print("\n" + "=" * 60)
        print("Test Results")
        print("=" * 60)
        for name, status, message in self.results:
            icon = {"PASS": "✓", "FAIL": "✗"}[status]
            print(f"  {icon} {name}")
            if message:
                print(f"    {message}")
        print(f"\nTotal: {self.passed} passed, {self.failed} failed")
        return self.failed == 0


def _read_events(directory: Path) -> list[dict]:
    events = []
    for path in sorted(directory.glob("mcp-usage-*.jsonl")):
        events += [json.loads(line) for line in path.read_text().splitlines() if line]
    return events


def _ping_server() -> "server_mod.InstrumentedFastMCP":
    server = server_mod.InstrumentedFastMCP("usage-test")

    @server.tool()
    def ping(texte: str = "") -> str:
        return "pong"

    return server


def test_anonymize_session(results: TestResult):
    print("\n[1] Anonymisation du mcp-session-id...")
    try:
        raw = "3ad5667e74a24c309b57c19a99dc79a4"
        a = usage.anonymize_session(raw)
        assert a == usage.anonymize_session(raw), "Empreinte instable pour une même session"
        assert a != usage.anonymize_session(raw + "x"), "Deux sessions, même empreinte"
        assert raw not in a and len(a) == 12, f"Empreinte inattendue : {a!r}"
        assert usage.anonymize_session(None) is None, "Pas de session → None"
        assert usage.anonymize_session("") is None, "Session vide → None"
        results.add("Session anonymisée (stable, courte, non réversible)", True)
    except Exception as e:
        results.add("Session anonymisée (stable, courte, non réversible)", False, str(e))


def test_store_writes_monthly_jsonl(results: TestResult):
    print("\n[2] Historique JSONL mensuel...")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store = usage.UsageStore(Path(tmp) / "usage")
            store.record(tool="query_sql", client="claude", status="ok", dur_ms=90, sid="abc123abc123")
            store.record(tool="visualize", client="other", status="error", dur_ms=2, sid=None)
            files = list((Path(tmp) / "usage").glob("mcp-usage-*.jsonl"))
            assert len(files) == 1, f"Un fichier mensuel attendu, trouvé : {files}"
            assert len(files[0].stem) == len("mcp-usage-2026-11"), f"Nom inattendu : {files[0].name}"
            events = _read_events(Path(tmp) / "usage")
            assert len(events) == 2, f"2 événements attendus, {len(events)} lus"
            assert set(events[0]) == {"ts", "tool", "client", "status", "dur_ms", "sid"}, (
                f"Champs inattendus : {sorted(events[0])}"
            )
            assert events[0]["ts"].endswith("+00:00"), "Horodatage UTC attendu"
            assert events[1]["sid"] is None
        results.add("Historique JSONL mensuel écrit", True)
    except Exception as e:
        results.add("Historique JSONL mensuel écrit", False, str(e))


def test_store_failure_is_silent(results: TestResult):
    print("\n[3] Écriture impossible : l'appel d'outil continue...")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "fichier"
            blocker.write_text("pas un répertoire")
            store = usage.UsageStore(blocker / "usage")
            store.record(tool="ping", client="unknown", status="ok", dur_ms=1, sid=None)
            store.record(tool="ping", client="unknown", status="ok", dur_ms=1, sid=None)
        results.add("Échec d'écriture absorbé", True)
    except Exception as e:
        results.add("Échec d'écriture absorbé", False, f"Exception propagée : {e}")


def test_hostile_tool_name(results: TestResult):
    print("\n[3b] Nom d'outil hostile (surrogate isolé, très long)...")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store = usage.UsageStore(Path(tmp))
            store.record(tool="\ud800sonde", client="other", status="error", dur_ms=0, sid=None)
            store.record(tool="x" * 10_000, client="other", status="error", dur_ms=0, sid=None)
            events = _read_events(Path(tmp))
            assert len(events) == 2, f"2 événements attendus, {len(events)} lus"
            assert len(events[1]["tool"]) <= usage.MAX_TOOL_NAME, "Nom d'outil non tronqué"
        results.add("Nom d'outil hostile absorbé et tronqué", True)
    except Exception as e:
        results.add("Nom d'outil hostile absorbé et tronqué", False, f"{type(e).__name__}: {e}")


def test_disabled_by_default(results: TestResult):
    print("\n[4] Désactivé par défaut (stdio)...")
    try:
        usage.configure_store(None)
        assert usage.get_store() is None, "Aucun historique ne doit être actif par défaut"
        out = asyncio.run(_ping_server().call_tool("ping", {}))
        assert out is not None
        results.add("Aucun historique hors mode HTTP", True)
    except Exception as e:
        results.add("Aucun historique hors mode HTTP", False, str(e))


def test_call_tool_records_without_arguments(results: TestResult):
    print("\n[5] Un appel d'outil est historisé, sans ses arguments...")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            usage.configure_store(Path(tmp))
            try:
                asyncio.run(_ping_server().call_tool("ping", {"texte": "secret-utilisateur"}))
            finally:
                usage.configure_store(None)
            events = _read_events(Path(tmp))
            assert len(events) == 1, f"1 événement attendu, {len(events)} lus"
            ev = events[0]
            assert ev["tool"] == "ping" and ev["status"] == "ok", ev
            assert "secret-utilisateur" not in json.dumps(ev), "Argument utilisateur historisé !"
        results.add("Appel historisé sans arguments", True)
    except Exception as e:
        results.add("Appel historisé sans arguments", False, str(e))


def test_http_session_is_counted(results: TestResult):
    print("\n[6] Bout en bout HTTP : session comptée via mcp-session-id...")
    try:
        from starlette.testclient import TestClient

        with tempfile.TemporaryDirectory() as tmp:
            usage.configure_store(Path(tmp))
            server = _ping_server()
            server.settings.json_response = True
            # Comme run_http derrière le reverse proxy : pas de filtre sur l'en-tête Host.
            from mcp.server.transport_security import TransportSecuritySettings
            server.settings.transport_security = TransportSecuritySettings(
                enable_dns_rebinding_protection=False,
            )
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            }
            try:
                with TestClient(server.streamable_http_app()) as client:
                    init = client.post("/mcp", headers=headers, json={
                        "jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "claude-ai", "version": "0"}},
                    })
                    assert init.status_code == 200, f"initialize → {init.status_code}"
                    raw_sid = init.headers["mcp-session-id"]
                    h = {**headers, "mcp-session-id": raw_sid, "mcp-protocol-version": "2025-06-18"}
                    client.post("/mcp", headers=h, json={
                        "jsonrpc": "2.0", "method": "notifications/initialized"})
                    for i in (2, 3):
                        r = client.post("/mcp", headers=h, json={
                            "jsonrpc": "2.0", "id": i, "method": "tools/call",
                            "params": {"name": "ping", "arguments": {}}})
                        assert r.status_code == 200, f"tools/call → {r.status_code}"
            finally:
                usage.configure_store(None)
            events = _read_events(Path(tmp))
            assert len(events) == 2, f"2 appels attendus, {len(events)} lus"
            sids = {ev["sid"] for ev in events}
            assert sids == {usage.anonymize_session(raw_sid)}, f"Empreintes : {sids}"
            assert raw_sid not in json.dumps(events), "Identifiant de session brut historisé"
            assert events[0]["client"] == "claude", f"Client : {events[0]['client']}"
        results.add("Session HTTP comptée (empreinte)", True)
    except Exception as e:
        results.add("Session HTTP comptée (empreinte)", False, str(e))


def test_summarize(results: TestResult):
    print("\n[7] Rapport : sondes et erreurs instantanées mises à part...")
    try:
        ev = [
            {"ts": "2026-11-19T08:00:00+00:00", "tool": "query_sql", "client": "claude",
             "status": "ok", "dur_ms": 90, "sid": "s1"},
            {"ts": "2026-11-19T08:01:00+00:00", "tool": "visualize", "client": "claude",
             "status": "ok", "dur_ms": 900, "sid": "s1"},
            {"ts": "2026-11-19T09:00:00+00:00", "tool": "query_sql", "client": "cursor",
             "status": "error", "dur_ms": 300, "sid": "s2"},
            {"ts": "2026-11-19T10:00:00+00:00", "tool": "query_elus", "client": "other",
             "status": "error", "dur_ms": 1, "sid": "s3"},
            {"ts": "2026-11-20T10:00:00+00:00", "tool": "__verifymcp_auth_probe_ab__",
             "client": "other", "status": "error", "dur_ms": 0, "sid": "s4"},
        ]
        s = usage.summarize(ev)
        assert s["total_calls"] == 5, s
        assert s["probes"] == 1, f"Sondes : {s['probes']}"
        assert s["instant_errors"] == 1, f"Erreurs instantanées : {s['instant_errors']}"
        assert s["real_calls"] == 3, f"Appels réels : {s['real_calls']}"
        assert s["real_sessions"] == 2, f"Sessions réelles : {s['real_sessions']}"
        day = s["by_day"]["2026-11-19"]
        assert day == {"calls": 3, "sessions": 2}, f"Jour : {day}"
        assert s["by_tool"]["query_sql"] == {"ok": 1, "error": 1}, s["by_tool"]
        assert "__verifymcp_auth_probe_ab__" not in s["by_tool"], "Sonde comptée comme outil"
        text = usage.format_report(s)
        assert "Sessions distinctes" in text, "Rapport sans sessions distinctes"
        results.add("Rapport d'usage agrégé", True)
    except Exception as e:
        results.add("Rapport d'usage agrégé", False, str(e))


def main():
    print("=" * 60)
    print("Tests suivi d'usage persistant — andre-mcp")
    print("=" * 60)
    results = TestResult()
    test_anonymize_session(results)
    test_store_writes_monthly_jsonl(results)
    test_store_failure_is_silent(results)
    test_hostile_tool_name(results)
    test_disabled_by_default(results)
    test_call_tool_records_without_arguments(results)
    test_http_session_is_counted(results)
    test_summarize(results)
    return 0 if results.print_summary() else 1


if __name__ == "__main__":
    sys.exit(main())
