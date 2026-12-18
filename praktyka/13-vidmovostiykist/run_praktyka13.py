"""Run the pinned teaching stand in an isolated localhost workspace (stdlib only)."""
from argparse import ArgumentParser
from datetime import datetime
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from uuid import uuid4

from uchasnyk import HOST, UCHASNYKY, zapyt

HERE = Path(__file__).resolve().parent
CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TX = re.compile(r"T-[0-9a-f]{4}")
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
COORD = "koordynator_2pc.py"
CLIENT = "kliyent_bank.py"

class Lab:
    def __init__(self, path):
        self.path = path
        self.path.mkdir()
        self.processes = {}
        self.data = {}
    def event(self, s):
        with (self.path / "transcript.txt").open("a", encoding="utf-8") as f:
            f.write(s.rstrip() + "\n")
        print(s.rstrip(), flush=True)
    def audit_local_ports(self):
        for port in UCHASNYKY.values():
            with socket.socket() as test:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                test.bind((HOST, port))
    def up(self, name):
        out = self.path / ("console-" + name + ".txt")
        with out.open("ab") as stream:
            p = subprocess.Popen([sys.executable, "-u", str(HERE / "uchasnyk.py"), "--imya", name], cwd=self.path,
                                 stdout=stream, stderr=subprocess.STDOUT, env=ENV, creationflags=CREATE)
        self.processes[name] = p
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if p.poll() is not None:
                raise RuntimeError(f"{name} exited with {p.returncode}; see {out.name}")
            if any("слухаю " in ln for ln in out.read_text(encoding="utf-8", errors="replace").splitlines()[-2:]):
                self.event(f"START {name} via localhost TCP; output in {out.name}")
                return
            time.sleep(.04)
        raise TimeoutError(name)
    def stop(self, name):
        p = self.processes.pop(name)
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)
        self.event(f"STOP {name} (own process; exit={p.returncode})")
    def cli(self, name, *args, exitcode=0):
        proc = subprocess.run([sys.executable, "-u", str(HERE / name), *args], cwd=self.path, capture_output=True,
                              text=True, encoding="utf-8", timeout=22, env=ENV, creationflags=CREATE)
        self.event(f"> python {name} {' '.join(args)}\n{proc.stdout}{proc.stderr}[exit {proc.returncode}]")
        if proc.returncode != exitcode:
            raise RuntimeError(f"{name} returned {proc.returncode}, expected {exitcode}")
        return proc.stdout
    def mark(self, label):
        self.event("\n=== "+label+" ===")
    def check(self, condition, message):
        if not condition:
            raise RuntimeError("FAIL: "+message)
        self.event("PASS "+message)
    def state(self, label, balances, locked=(), tx=None):
        self.cli(CLIENT, "stan")
        states = {name: zapyt(port, {"dia": "stan"}) for name, port in UCHASNYKY.items()}
        actual = tuple(s["zalyshok"] for s in states.values())
        locks = tuple(name for name, s in states.items() if s["gotovyi"])
        self.check(actual == balances and locks == locked, f"{label}: balances={actual}, locked={locks}, total={sum(actual)}")
        if locked:
            self.check(all(states[n]["gotovyi"]["tx"] == tx for n in locked), f"{label}: each prepared account tracks {tx}")
        self.data[label] = states
        return states
    def start_all(self):
        self.audit_local_ports()
        for name in UCHASNYKY:
            self.up(name)
    def stop_all(self):
        for n in reversed(tuple(self.processes)):
            self.stop(n)
    def core(self, hold):
        self.mark("0 / START")
        self.start_all()
        self.state("0-initial",(1000,1000,1000))
        self.mark("1 / COMMIT")
        out = self.cli(COORD)
        self.check("ФІКСУЄМО" in out and out.count(": tak")==3,"3 yes votes and commit")
        self.data["tx-step1"] = TX.search(out).group()
        self.state("1-commit",(800,1150,1050))
        self.mark("2 / REJECT")
        out = self.cli(COORD, "--suma", "5000")
        self.check("U1: ni" in out and all(f"{n}: skasuvaty" in out for n in ("U2","U3")), "one no, abort sent to both yes-voters")
        self.data["tx-step2"] = TX.search(out).group()
        self.state("2-reject",(800,1150,1050))
        self.mark("3 / CRASH AFTER VOTES")
        out = self.cli(COORD,"--vpasty","pislia-holosuvannia",exitcode=1)
        tx = TX.search(out).group()
        self.data["tx-step3"] = tx
        self.state("3-blocked",(800,1150,1050),tuple(UCHASNYKY),tx)
        out = self.cli(CLIENT,"znyaty","U2","50")
        self.check("рахунок заблоковано" in out,"first U2 withdrawal rejected")
        before = time.monotonic()
        time.sleep(hold)
        elapsed = time.monotonic() - before
        self.event(f"Actual wait between two rejected withdrawals: {elapsed:.3f}s")
        out = self.cli(CLIENT,"znyaty","U2","50")
        self.check("рахунок заблоковано" in out,"second U2 withdrawal also rejected")
        self.state("3-after-wait",(800,1150,1050),tuple(UCHASNYKY),tx)
        self.mark("4 / RESTART ONLY U2")
        self.stop("U2")
        self.up("U2")
        self.state("4-restart",(800,1150,1050),tuple(UCHASNYKY),tx)
        console = (self.path / "console-U2.txt").read_text(encoding="utf-8")
        rec = next(line for line in reversed(console.splitlines()) if "відновлено з журналу" in line)
        self.event(rec)
        self.check("ГОТОВИЙ" in rec,"U2 replays durable PREPARED and stays blocked")
        self.mark("5 / COORDINATOR RECOVERS ABORT")
        out = self.cli(COORD,"--vidnovyty")
        self.check("рішення в журналі немає" in out and "СКАСОВУЄМО" in out,"missing durable decision resolves to abort")
        self.state("5-recovered",(800,1150,1050))
        self.mark("6 / COMMIT DELIVERED ONLY TO U1")
        out = self.cli(COORD,"--vpasty","pislia-pershoho-rishennia",exitcode=1)
        tx = TX.search(out).group()
        self.data["tx-step6"] = tx
        self.check("ФІКСУЄМО" in out and "рішення почув лише U1" in out,"commit recorded before simulated crash")
        self.state("6-only-U1",(600,1150,1050),("U2","U3"),tx)
        out = self.cli(CLIENT,"rozpytaty",tx)
        self.check("U1: знає рішення: zafiksovano" in out and out.count("проголосував «так», рішення не знає")==2,
                   "only U1 knows durable commit")
        self.mark("6 / RECOVER AND REPLAY COMMIT")
        out = self.cli(COORD,"--vidnovyty")
        self.check("у журналі рішення «zafiksovano»" in out,"recovery replays durable commit")
        self.state("6-done",(600,1300,1100))
        out = self.cli(COORD,"--vidnovyty")
        self.check("усі транзакції в журналі завершені" in out,"second recovery observes no pending transaction")
        self.state("6-idempotent",(600,1300,1100))
        self.event("ALL CORE SCENARIOS PASSED.")
    def bonus(self):
        self.mark("⭐1 / MEASURE FAILED WITHDRAWALS")
        self.start_all()
        self.cli(COORD,"--vpasty","pislia-holosuvannia",exitcode=1)
        t0=time.monotonic()
        rejects=0
        for i in range(20):
            time.sleep(max(0,t0+i*.25-time.monotonic()))
            result=zapyt(UCHASNYKY["U1"],{"dia":"operatsiia","delta":-10})
            denies=not result["ok"] and "рахунок заблоковано" in result["chomu"]
            rejects += int(denies)
            self.event(f"{time.monotonic()-t0:5.3f}s / {i+1:02d}: {result.get('chomu','unexpected success')}")
        time.sleep(max(0,t0+5-time.monotonic()))
        self.check(rejects==20,"20/20 withdrawals rejected over the 5 s window")
        self.cli(COORD,"--vidnovyty")
        self.state("bonus-after-abort",(1000,1000,1000))
        self.data["rejects"] = rejects

def main():
    parser = ArgumentParser()
    parser.add_argument("--hold", type=float, default=60, help="seconds between withdrawal attempts; official run: 60")
    parser.add_argument("--bonus", action="store_true", help="run the optional five-second refusal measurement only")
    args = parser.parse_args()
    if not 0 <= args.hold <= 300:
        parser.error("--hold must be between 0 and 300 seconds")
    label = "bonus" if args.bonus else "core"
    path = HERE / "runs"
    path.mkdir(exist_ok=True)
    lab = Lab(path / (datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+label+"-"+uuid4().hex[:6]))
    print(f"Evidence: {lab.path}", flush=True)
    try:
        lab.bonus() if args.bonus else lab.core(args.hold)
        (lab.path / "states.json").write_text(json.dumps(lab.data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    finally:
        lab.stop_all()

if __name__ == "__main__":
    main()
