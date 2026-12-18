"""Коротке демо проєкту: збій P2 під час обчислення на локальному стенді."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent
PORTS = (50030, 50090)
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
DIGEST = "44a33a7d1ae67fbc"


def command(script, *args):
    return [sys.executable, "-B", script, *args]


def invoke(script, *args, timeout=8):
    return sp.run(command(script, *args), cwd=HERE, env=ENV,
                  stdout=sp.PIPE, stderr=sp.STDOUT, encoding="utf-8", timeout=timeout)


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def assert_free():
    from contextlib import ExitStack
    with ExitStack() as stack:
        for port in PORTS:
            sock = stack.enter_context(socket.socket())
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", port))


def status():
    return invoke("zapuskach.py", "stan").stdout


def rows_stadion(text):
    return re.findall(r"(?m)^(broker|P[123])\s+(\d+)\s+працює\s+(\d+)\s+",text)


def main():
    assert_free()
    etalon = json.loads((HERE / "etalon.json").read_text(encoding="utf-8"))
    assert etalon["suma"] == DIGEST, "Неправильний послідовний еталон"
    out = HERE / "evidence" / ("demo-p2-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    out.mkdir(exist_ok=False)
    launch_log = out / "stend.txt"
    coord_log = out / "koordynator.txt"
    with launch_log.open("wb") as stream:
        stand = sp.Popen(command("zapuskach.py", "up"), cwd=HERE, env=ENV, stdout=stream, stderr=sp.STDOUT)
        knows_own = False
        coordinator = None
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                assert stand.poll() is None, "Запускальник завершився"
                text = status()
                if len(rows_stadion(text)) == 4:
                    knows_own = True
                    break
                time.sleep(.1)
            else:
                raise TimeoutError("Не відкрилися всі чотири процеси")
            (out / "stan-do.txt").write_text(text, encoding="utf-8")
            print("Працюють брокер та P1, P2, P3.", flush=True)
            with coord_log.open("wb") as f:
                coordinator = sp.Popen(command("koordynator.py", "--shmatok", "10",
                                               "--taimaut", "10", "--bez-postupu"),
                                       cwd=HERE, env=ENV, stdout=f, stderr=sp.STDOUT)
                time.sleep(1.7)
                assert coordinator.poll() is None, "Обчислення закінчилося раніше за втручання"
                action = invoke("zapuskach.py", "stop", "P2")
                (out / "stop-p2.txt").write_text(action.stdout, encoding="utf-8")
                assert action.returncode == 0 and "✔" in action.stdout, action.stdout
                print("P2 зупинено під час обчислення.", flush=True)
                assert coordinator.wait(timeout=45) == 0
            text = status()
            (out / "stan-pislia.txt").write_text(text, encoding="utf-8")
            after = {name:(int(pid),int(restarts)) for name,pid,restarts in rows_stadion(text)}
            assert after["P2"][1] >= 1, text
            result = read(coord_log)
            stend = read(launch_log)
            assert "✔ результат збігається з послідовним" in result and "бракує рядків" not in result, result
            pending = re.search(r"повертаю в чергу непідтверджених: (\d+)", stend)
            assert pending and int(pending[1]) >= 1, "У цьому прогоні не зафіксовано повторної видачі"
            restarted = re.search(r"P2 перезапущено \(раз \d+\), без нього було ([\d.,]+) с",stend)
            assert restarted
            elapsed = re.search(r"час через брокер: ([\d.]+) с",result)[1]
            summary = {"worker": "P2", "requeued_tasks": int(pending[1]),
                       "worker_restart_seconds": float(restarted[1].replace(",",".")),
                       "rows": etalon["H"], "reference_hash": DIGEST, "calculation_seconds": float(elapsed)}
            (out / "summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            print(f"Повернуто завдань: {pending[1]}. P2 перезапустився за {restarted[1]} с. "
                  f"Зібрано {etalon['H']} рядків за {elapsed} с, сума {DIGEST}.", flush=True)
            print(f"Підтвердження: {out.relative_to(HERE)}", flush=True)
        finally:
            if coordinator is not None and coordinator.poll() is None:
                coordinator.terminate()
                coordinator.wait(timeout=5)
            if stand.poll() is None:
                # Порт перед запуском був вільний; викликаємо down лише власного стенда.
                if knows_own:
                    invoke("zapuskach.py", "down")
                else:
                    # Якщо не всі працівники встигли піднятися, приймаємо тільки наш реальний pid брокера.
                    text = status()
                    if any(name=="broker" for name,_,_ in rows_stadion(text)):
                        invoke("zapuskach.py", "down")
                stand.wait(timeout=10)


if __name__ == "__main__":
    main()
