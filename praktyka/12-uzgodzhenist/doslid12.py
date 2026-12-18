"""Відтворювані досліди практичної 12, тільки TCP 127.0.0.1:50051–50053."""
import argparse
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys
import time

from replika import HOST, REPLIKY, zapyt

HERE = Path(__file__).resolve().parent
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
LWW = (
    "import runpy, sys; from kontrol import zlyttia_lww; "
    "sys.modules['zlyttia'] = zlyttia_lww; runpy.run_path('replika.py', run_name='__main__')"
)
COMMON = "Спільний замір: 9.8 с"
LEFT = "Ліворуч, R1 пізніше: 3.2 с"
RIGHT = "Праворуч, R3 раніше: 4.1 с"
MAJORITY = "Підтверджено більшістю"


def command(*args):
    p = sp.run([sys.executable, "-B", *args], cwd=HERE, env=ENV, check=True,
               encoding="utf-8", stdout=sp.PIPE, stderr=sp.STDOUT, timeout=30)
    return p.stdout


def client(*args):
    return command("kliyent_kv.py", *args)


def rpc(node, action, **args):
    return zapyt(REPLIKY[node][0], {"dia": action, **args}, taimaut=5)


def timed(node, action, **args):
    before = time.perf_counter()
    res = rpc(node, action, **args)
    return {"ms": round((time.perf_counter() - before) * 1000, 3), "response": res}


def check_ports():
    assert HOST == "127.0.0.1"
    with ExitStack() as stack:
        for port, _ in REPLIKY.values():
            sock = stack.enter_context(socket.socket())
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((HOST, port))


def end_child(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=3)
        except sp.TimeoutExpired:
            p.kill()
            p.wait(timeout=3)


@contextmanager
def cluster(where, delay=300, lww=False, r3_shift=None):
    check_ports()
    with ExitStack() as stack:
        children = {}
        where.mkdir(exist_ok=False)
        for node in REPLIKY:
            log = stack.enter_context((where / f"{node}.txt").open("w", encoding="utf-8"))
            extra = ["--zsuv", str(r3_shift)] if node == "R3" and r3_shift is not None else []
            entry = ["-c", LWW] if lww else ["replika.py"]
            p = sp.Popen([sys.executable, "-B", "-u", *entry, "--imya", node,
                          "--zatrymka-ms", str(delay), *extra],
                         cwd=HERE, env=ENV, stdout=log, stderr=sp.STDOUT)
            stack.callback(end_child, p)
            children[node] = p
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            assert all(p.poll() is None for p in children.values()), "Репліка завершилася"
            try:
                if all(rpc(n, "stan")["imya"] == n for n in REPLIKY):
                    break
            except OSError:
                time.sleep(.025)
        else:
            raise TimeoutError("Репліки не відкрились")
        yield


def records(node, key="zamiry"):
    state = rpc(node, "stan")
    return {r["tekst"] for r in state["dani"].get(key, {"znach": []})["znach"]}


def await_states(want):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = {n: records(n) for n in REPLIKY}
        if current == want:
            return {n: sorted(v) for n, v in current.items()}
        time.sleep(.025)
    raise AssertionError(f"Фактично {current}; очікували {want}")


def normal_windows(root):
    results = {}
    for delay in (300, 50):
        three = []
        for i in range(1, 4):
            path = root / f"window-{delay}-{i}"
            with cluster(path, delay=delay):
                initial = timed("R1", "dodaty", kliuch="zamiry", znach=COMMON)
                assert initial["response"]["ok"]
                stale = rpc("R3", "chytaty", kliuch="zamiry")
                assert stale["ok"] and stale["versiya"] is None, stale
                await_states({n: {COMMON} for n in REPLIKY})
                t = client("vikno", "--do", "R1", "--z", "R3", "--raz", "10")
                m = re.search(r"медіана (\d+) мс · мін (\d+) · макс (\d+)", t)
                assert m, t
                three.append(dict(run=i, median_ms=int(m[1]), min_ms=int(m[2]), max_ms=int(m[3]),
                                  immediately_stale=True, write_ms=initial["ms"]))
                (path / "vikno.txt").write_text(t, encoding="utf-8")
        results[str(delay)] = three
    return results


def partition(root, tag, lww, shift=None):
    path = root / tag
    with cluster(path, lww=lww, r3_shift=shift):
        initial = timed("R1", "dodaty", kliuch="zamiry", znach=COMMON)
        assert initial["response"]["ok"]
        before = await_states({n: {COMMON} for n in REPLIKY})
        out = ["СТАН ДО РОЗРИВУ", client("stan"), client("rozryv", "R3")]
        t0 = time.perf_counter()
        first = timed("R3", "dodaty", kliuch="zamiry", znach=RIGHT)
        time.sleep(.08)
        gap_ms = round((time.perf_counter() - t0) * 1000, 3)
        second = timed("R1", "dodaty", kliuch="zamiry", znach=LEFT)
        assert first["response"]["ok"] and second["response"]["ok"]
        difference_ms = round(1000 * (first["response"]["versiya"]["ts"] -
                                      second["response"]["versiya"]["ts"]), 1)
        if shift is None:
            assert 0 < gap_ms < 500 and difference_ms > 0
        else:
            assert difference_ms < 0
        occupied = await_states({"R1": {COMMON, LEFT}, "R2": {COMMON, LEFT}, "R3": {COMMON, RIGHT}})
        out += ["СТАН ПІД ЧАС РОЗРИВУ", client("stan"), client("zyednaty")]
        expected = ({COMMON, RIGHT} if shift is None else {COMMON, LEFT}) if lww else {COMMON, LEFT, RIGHT}
        after = await_states({n: expected for n in REPLIKY})
        out += ["СТАН ПІСЛЯ ВІДНОВЛЕННЯ", client("stan")]
        (path / "stan.txt").write_text("\n".join(out), encoding="utf-8")
        return {"before": before, "during": occupied, "after": after,
                "R3_write_then_R1_ms": gap_ms, "R3_apparent_lead_ms": difference_ms,
                "accepted": 3, "left_after": len(expected)}


def quorum(root):
    path = root / "quorum"
    with cluster(path):
        start = timed("R1", "dodaty", kliuch="zamiry", znach=COMMON, W=1)
        assert start["response"]["ok"]
        await_states({n: {COMMON} for n in REPLIKY})
        split = client("rozryv", "R3")
        rows = [
            ("R3 W=2", timed("R3", "dodaty", kliuch="zamiry", znach="Спроба меншості", W=2)),
            ("R1 W=2", timed("R1", "dodaty", kliuch="zamiry", znach=MAJORITY, W=2)),
            ("R3 R=2", timed("R3", "chytaty", kliuch="zamiry", R=2)),
            ("R3 R=1", timed("R3", "chytaty", kliuch="zamiry", R=1)),
        ]
        assert [x["response"]["ok"] for _, x in rows] == [False, True, False, True]
        assert {k["tekst"] for k in rows[3][1]["response"]["versiya"]["znach"]} == {COMMON}
        details = []
        for label, x in rows:
            res = x["response"]
            details.append({"case": label, "ms": x["ms"], "ok": res["ok"],
                            "value": res["chomu"] if not res["ok"] else
                            [k["tekst"] for k in res["versiya"]["znach"]]})
        (path / "quorum.txt").write_text(split + "\n" + "\n".join(
            f"{r['case']}: {'✔' if r['ok'] else '❌'} {r['ms']:.3f} мс · {r['value']}" for r in details
        )+"\n", encoding="utf-8")
        return {"write_W1_ms": start["ms"], "cases": details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="logs/windows")
    a = parser.parse_args()
    root = (HERE / a.out).resolve()
    if not root.is_relative_to(HERE / "logs"):
        parser.error("--out має бути підкаталогом logs у цій практичній")
    root.mkdir(exist_ok=False, parents=True)
    tests = []
    for mode, extra, expected in (("lww", ["kontrol/zlyttia_lww.py"], 4), ("merge", [], 6)):
        log = command("perevirka_zlyttia.py", *extra)
        assert f"пройдено {expected} з 6" in log
        (root / f"tests-{mode}.txt").write_text(log, encoding="utf-8")
        tests.append(expected)
    print("Тести: LWW 4/6 → злиття 6/6", flush=True)
    windows = normal_windows(root)
    print("Вікна (три серії по 10):", windows, flush=True)
    lww = partition(root, "partition-lww", True)
    merged = partition(root, "partition-merge", False)
    control = partition(root, "partition-lww-without-skew", True, shift=0)
    print("Розрив: LWW 2/3, злиття 3/3, LWW без зсуву зберігає пізніший запис", flush=True)
    q = quorum(root)
    data = {"test_passed": tests, "windows": windows, "lww": lww, "merge": merged,
            "lww_without_skew": control, "quorum": q}
    (root / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("Кворум:", q, flush=True)


if __name__ == "__main__":
    main()
