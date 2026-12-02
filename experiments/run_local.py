"""Orchestrateur d'expériences (exécution locale, sans Docker).

Lance toute la chaîne sur une seule machine :
  broker MQTT (amqtt) -> passerelle Edge -> émulateur WAN -> API Cloud
puis le générateur de charge, injecte les perturbations du scénario aux
instants prévus, attend que la file Edge se vide, exporte les données et
lance l'outil SLO.

  python experiments/run_local.py --scenario nominal
  python experiments/run_local.py --all
  python experiments/run_local.py --scenario wan_cut --duration 60

Résultats : reports/<scénario>/ (rapport_slo.md, verdict.json, données brutes,
graphiques, journaux des composants).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import psutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from edgeslo import slo_check  # noqa: E402

ADMIN = "local-admin-token"
SECRET = "local-node-secret"
PORTS = {"cloud": 8000, "wan": 8080, "edge": 9101, "mqtt": 1883}

# Compteurs Prometheus relevés chaque seconde (efficacité réseau).
NET_COUNTERS = {
    "edge": ("edge_wan_payload_bytes_total", "edge_wan_requests_total", "edge_forwarded_total"),
    "wan": ("wan_bytes_total",),
}
RAPL = Path("/sys/class/powercap/intel-rapl:0")


def parse_prom(text: str, names: tuple[str, ...]) -> dict[str, float]:
    """Lignes 'nom{labels} valeur' -> {'nom{labels}': valeur} pour les noms voulus."""
    out = {}
    for line in text.splitlines():
        if line.startswith("#") or not line.startswith(names):
            continue
        key, _, val = line.rpartition(" ")
        try:
            out[key] = float(val)
        except ValueError:
            pass
    return out


def read_rapl() -> tuple[float, float] | None:
    """Énergie du package CPU (µJ) et sa valeur max, si Intel RAPL est lisible (Linux)."""
    try:
        return (float((RAPL / "energy_uj").read_text()),
                float((RAPL / "max_energy_range_uj").read_text()))
    except (OSError, ValueError):
        return None


class Stack:
    def __init__(self, run_dir: Path, wan_rate_kbps: float, extra_env: dict | None = None):
        self.run_dir = run_dir
        self.logs = run_dir / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.data = run_dir / "data"
        self.procs: dict[str, subprocess.Popen] = {}
        self.env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "ADMIN_TOKEN": ADMIN,
                    "NODE_ID": "edge-01", "NODE_SECRET": SECRET,
                    "NODE_SECRETS": f"edge-01:{SECRET}",
                    "CLOUD_DB": str(self.data / "cloud" / "events.db"),
                    "EDGE_DATA_DIR": str(self.data / "edge"),
                    "CLOUD_URL": f"http://127.0.0.1:{PORTS['wan']}",
                    "WAN_UPSTREAM": f"http://127.0.0.1:{PORTS['cloud']}",
                    "WAN_RATE_KBPS": str(wan_rate_kbps),
                    "MQTT_HOST": "127.0.0.1", "PYTHONUNBUFFERED": "1",
                    "PYTHONUTF8": "1",  # journaux en UTF-8 aussi sous Windows
                    **{k: str(v) for k, v in (extra_env or {}).items()}}
        self.cmds = {
            "broker": ["amqtt", "-c", str(ROOT / "deploy/mqtt/amqtt.yaml")],
            "cloud": [sys.executable, "-m", "edgeslo.cloud_api"],
            "wan": [sys.executable, "-m", "edgeslo.wan_emulator"],
            "edge": [sys.executable, "-m", "edgeslo.edge_gateway"],
        }
        self.resources: list[list] = []
        self._sampling = False
        # compteurs cumulés malgré les redémarrages (un compteur qui baisse = processus relancé)
        self.net_total: dict[str, float] = {}
        self._net_last: dict[str, float] = {}
        self.rapl_uj = 0.0
        self._rapl_last: tuple[float, float] | None = None

    # ---- processus ----
    def start(self, name: str) -> None:
        log = open(self.logs / f"{name}.log", "a", encoding="utf-8")
        self.procs[name] = subprocess.Popen(self.cmds[name], env=self.env, stdout=log,
                                            stderr=subprocess.STDOUT, cwd=ROOT)

    def stop(self, name: str) -> None:
        p = self.procs.get(name)
        if p and p.poll() is None:
            # arrêt brutal = vraie panne. kill() = SIGKILL sous Linux/macOS,
            # TerminateProcess sous Windows (signal.SIGKILL n'y existe pas).
            # On tue aussi les enfants : sous Windows, le python.exe d'un venv
            # et les lanceurs .exe (amqtt) démarrent un processus fils.
            try:
                children = psutil.Process(p.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                children = []
            p.kill()
            for c in children:
                try:
                    c.kill()
                except psutil.NoSuchProcess:
                    pass
            p.wait()
            psutil.wait_procs(children, timeout=5)

    def wait_http(self, url: str, timeout: float = 20) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if httpx.get(url, timeout=1).status_code < 500:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"{url} ne répond pas")

    def wait_port(self, port: int, timeout: float = 20) -> None:
        import socket
        deadline = time.time() + timeout
        while time.time() < deadline:
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    return
            time.sleep(0.2)
        raise RuntimeError(f"port {port} fermé")

    def up(self) -> None:
        self.start("broker")
        self.wait_port(PORTS["mqtt"])
        self.start("cloud")
        self.wait_http(f"http://127.0.0.1:{PORTS['cloud']}/health")
        self.start("wan")
        self.wait_http(f"http://127.0.0.1:{PORTS['wan']}/_wan/metrics")
        self.start("edge")
        self.wait_http(f"http://127.0.0.1:{PORTS['edge']}/health")
        time.sleep(1.5)  # abonnement MQTT de la passerelle

    def down(self) -> None:
        self._sampling = False
        for name in list(self.procs):
            self.stop(name)

    # ---- mesure des ressources ----
    def sample_resources(self) -> None:
        self._sampling = True
        cache: dict[int, psutil.Process] = {}
        while self._sampling:
            t = time.time()
            for name, p in list(self.procs.items()):
                if p.poll() is not None:
                    continue
                # tout l'arbre : sous Windows, le python.exe d'un venv (et amqtt.exe)
                # n'est qu'un lanceur, le vrai travail est fait par un processus fils
                try:
                    root = cache.setdefault(p.pid, psutil.Process(p.pid))
                    tree = [root] + [cache.setdefault(c.pid, c)
                                     for c in root.children(recursive=True)]
                except psutil.Error:
                    continue
                pct = cpu_s = rss = 0.0
                for ps in tree:
                    try:
                        ct = ps.cpu_times()
                        pct += ps.cpu_percent(None)
                        cpu_s += ct.user + ct.system
                        rss += ps.memory_info().rss / 1e6
                    except psutil.Error:
                        pass
                self.resources.append([t, name, pct, cpu_s, rss])
            self.sample_network()
            self.sample_rapl()
            time.sleep(1)

    def sample_network(self) -> None:
        for comp, names in NET_COUNTERS.items():
            path = "/metrics" if comp == "edge" else "/_wan/metrics"
            try:
                text = httpx.get(f"http://127.0.0.1:{PORTS[comp]}{path}", timeout=1).text
            except httpx.HTTPError:
                continue  # composant arrêté (panne injectée) : on garde le cumul
            for key, val in parse_prom(text, names).items():
                last = self._net_last.get(key, 0.0)
                delta = val - last if val >= last else val  # remise à zéro
                self.net_total[key] = self.net_total.get(key, 0.0) + delta
                self._net_last[key] = val

    def sample_rapl(self) -> None:
        r = read_rapl()
        if r is None:
            return
        if self._rapl_last is not None:
            d = r[0] - self._rapl_last[0]
            self.rapl_uj += d if d >= 0 else d + r[1]  # débordement du compteur
        self._rapl_last = r

    # ---- perturbations ----
    def wan(self, **cfg) -> None:
        httpx.post(f"http://127.0.0.1:{PORTS['wan']}/_wan/config", json=cfg,
                   headers={"X-Admin-Token": ADMIN}, timeout=5)

    def apply(self, fault: dict) -> None:
        t, p = fault["type"], fault.get("params", {})
        if t == "wan_delay_loss":
            self.wan(**p)
        elif t == "wan_down":
            self.wan(down=True)
        elif t == "cloud_down":
            self.stop("cloud")
        elif t == "broker_down":
            self.stop("broker")
        elif t == "edge_restart":
            self.stop("edge")
        elif t == "edge_storage_full":
            httpx.post(f"http://127.0.0.1:{PORTS['edge']}/admin/capacity",
                       params={"max_queue": p["max_queue"]},
                       headers={"X-Admin-Token": ADMIN}, timeout=5)
        else:
            raise ValueError(t)

    def revert(self, fault: dict) -> None:
        t = fault["type"]
        if t == "wan_delay_loss":
            self.wan(delay_ms=0, loss_pct=0)
        elif t == "wan_down":
            self.wan(down=False)
        elif t in ("cloud_down", "broker_down", "edge_restart"):
            name = {"cloud_down": "cloud", "broker_down": "broker", "edge_restart": "edge"}[t]
            self.start(name)
        elif t == "edge_storage_full":
            httpx.post(f"http://127.0.0.1:{PORTS['edge']}/admin/capacity",
                       params={"max_queue": 200000}, headers={"X-Admin-Token": ADMIN}, timeout=5)

    # ---- charge et collecte ----
    def start_load(self, cfg: dict, sent_csv: Path) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-m", "edgeslo.load_generator", "--broker", f"127.0.0.1:{PORTS['mqtt']}",
             "--clients", str(cfg["clients"]), "--rate", str(cfg["rate"]),
             "--duration", str(cfg["duration"]), "--out", str(sent_csv)],
            env=self.env, cwd=ROOT, stdout=open(self.logs / "load.log", "w", encoding="utf-8"),
            stderr=subprocess.STDOUT)

    def export_events(self) -> str:
        return httpx.get(f"http://127.0.0.1:{PORTS['cloud']}/api/export.csv",
                         headers={"X-Admin-Token": ADMIN}, timeout=60).text

    def collect(self) -> None:
        """Les fichiers Edge (drops, downtime) sont déjà dans run_dir/data/edge."""

    def backlog(self) -> int | None:
        try:
            return httpx.get(f"http://127.0.0.1:{PORTS['edge']}/health", timeout=2).json()["backlog"]
        except (httpx.HTTPError, KeyError, ValueError):
            return None


def run_scenario(name: str, sc: dict, defaults: dict, out_root: Path, duration=None,
                 stack_factory=None) -> dict:
    cfg = {**defaults, **{k: v for k, v in sc.items() if k in defaults}}
    if duration:
        cfg["duration"] = duration
    run_dir = out_root / name
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    print(f"\n=== Scénario {name} : {sc.get('description', '')}")
    if stack_factory:
        stack = stack_factory(run_dir, cfg["wan_rate_kbps"])
    else:
        stack = Stack(run_dir, cfg["wan_rate_kbps"], sc.get("edge_env"))
    faults_log: list[list] = []
    try:
        stack.up()
        threading.Thread(target=stack.sample_resources, daemon=True).start()
        sent_csv = run_dir / "data" / "sent.csv"
        sent_csv.parent.mkdir(parents=True, exist_ok=True)
        load = stack.start_load(cfg, sent_csv)
        t_load = time.time() + 1.5  # le générateur démarre 1,5 s après son lancement
        timeline = []
        for f in sc.get("faults", []):
            timeline.append((f["at"], "apply", f))
            timeline.append((f["at"] + f["for"], "revert", f))
        timeline.sort(key=lambda x: x[0])
        active: dict[int, float] = {}
        for at, action, f in timeline:
            delay = t_load + at - time.time()
            if delay > 0:
                time.sleep(delay)
            if action == "apply":
                active[id(f)] = time.time()
                stack.apply(f)
                print(f"  t={at:>3}s  panne injectée : {f['type']} {f.get('params', '')}")
            else:
                stack.revert(f)
                off = getattr(stack, "clock_offset", 0.0)
                faults_log.append([active.pop(id(f)) + off, time.time() + off, f["type"],
                                   json.dumps(f.get("params", {}))])
                print(f"  t={at:>3}s  fin de panne    : {f['type']}")
        load.wait()
        if hasattr(load, "after"):
            load.after()
        # attendre que l'Edge ait tout transmis
        deadline = time.time() + 90
        while time.time() < deadline:
            b = stack.backlog()
            if b == 0:
                break
            time.sleep(1)
        time.sleep(3)
        with open(run_dir / "data" / "faults.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["t_start", "t_end", "type", "params"])
            w.writerows(faults_log)
        (run_dir / "data" / "events.csv").write_text(stack.export_events(), encoding="utf-8")
        stack.collect()
        with open(run_dir / "data" / "resources.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["t", "component", "cpu_pct", "cpu_s", "rss_mb"])
            w.writerows(stack.resources)
        if hasattr(stack, "sample_network"):
            stack.sample_network()  # dernier relevé, file Edge vidée
            with open(run_dir / "data" / "network.csv", "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["counter", "value"])
                w.writerows(sorted(stack.net_total.items()))
            if stack._rapl_last is not None:  # noqa: SLF001
                with open(run_dir / "data" / "energy_measured.csv", "w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(["source", "joules", "note"])
                    w.writerow(["rapl_package", stack.rapl_uj / 1e6,
                                "Intel RAPL, package CPU entier (tous processus)"])
    finally:
        stack.down()

    args = argparse.Namespace(
        events=str(run_dir / "data/events.csv"), sent=str(run_dir / "data/sent.csv"),
        faults=str(run_dir / "data/faults.csv"), drops=str(run_dir / "data/edge/edge_drops.csv"),
        resources=str(run_dir / "data/resources.csv"),
        network=str(run_dir / "data/network.csv"),
        energy_measured=str(run_dir / "data/energy_measured.csv"),
        edge_downtime=str(run_dir / "data/edge/edge_downtime.csv"), slo=str(ROOT / "slo/slo.yaml"),
        out=str(run_dir), name=name)
    s = slo_check.run(args)
    print(f"  => {'SLO RESPECTÉ' if s['respected'] else 'SLO VIOLÉ'} | sous seuil "
          f"{s['good_pct']:.2f} % | pertes {s['loss_pct']:.3f} % | p99 {slo_check.fmt_s(s['p99'])}")
    for inc in s["incidents"]:
        print(f"     incident : {inc['responsible_label']} ({inc['detail']}) "
              f"MTTD {slo_check.fmt_s(inc['mttd_s'])} MTTR {slo_check.fmt_s(inc['mttr_s'])}")
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scenario", action="append", help="nom du scénario (répétable)")
    p.add_argument("--all", action="store_true")
    p.add_argument("--duration", type=float)
    p.add_argument("--config", default=str(ROOT / "experiments/scenarios.yaml"))
    p.add_argument("--out", default=str(ROOT / "reports"))
    args = p.parse_args()
    conf = yaml.safe_load(open(args.config, encoding="utf-8"))
    names = list(conf["scenarios"]) if args.all else (args.scenario or ["nominal"])
    results = {}
    for n in names:
        results[n] = run_scenario(n, conf["scenarios"][n], conf["defaults"],
                                  Path(args.out), args.duration)
    summary_path = Path(args.out) / "summary.json"
    old = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    old.update({n: {k: s[k] for k in ("respected", "good_pct", "loss_pct", "p50", "p95", "p99",
                                       "sent", "received", "lost")} |
                {"incidents": [{k: i[k] for k in ("responsible_label", "detail", "mttd_s",
                                                  "mttr_s", "duration_s", "late", "lost")}
                               for i in s["incidents"]]}
                for n, s in results.items()})
    summary_path.write_text(json.dumps(old, indent=2, ensure_ascii=False, default=float),
                            encoding="utf-8")


if __name__ == "__main__":
    main()
