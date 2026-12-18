"""Клієнт служби «журнал замірів».

За замовчуванням написаний **наївно** — рівно так, як пишуть, поки мережа
не підвела жодного разу: без таймауту, без повторів, без ключа.
Прапорцями вмикаються виправлення — по одному, щоб було видно, що дає кожне.

    python kliyent.py                          # наївно, напряму до служби
    python kliyent.py --port 50010             # через ненадійну мережу
    python kliyent.py --port 50010 --taimaut 2
    python kliyent.py --port 50010 --taimaut 2 --sprob 4
    python kliyent.py --port 50010 --taimaut 2 --sprob 4 --kliuch

Наприкінці клієнт питає службу, скільки записів вона насправді нарахувала,
і порівнює з тим, скільки надіслав. Розбіжність — і є те, що ви шукаєте.
"""

import argparse
import json
import socket
import time
import uuid

HOST = "127.0.0.1"


def poslaty(port, zapyt, taimaut):
    """Одна спроба: з'єднатись, надіслати рядок, дочекатись рядка у відповідь."""
    with socket.create_connection((HOST, port), timeout=taimaut) as s, s.makefile("rwb") as f:
        f.write((json.dumps(zapyt, ensure_ascii=False) + "\n").encode())
        f.flush()
        ryadok = f.readline()
        if not ryadok:
            raise ConnectionError("з’єднання закрито без відповіді")
        return json.loads(ryadok)


class SprobyVycherpano(Exception):
    """Навіть якщо жодної відповіді не отримано, враховуємо всі спроби."""
    def __init__(self, sprob, prychyna):
        self.sprob = sprob
        super().__init__(f"{type(prychyna).__name__}: {prychyna}")


def poslaty_z_povtoramy(port, zapyt, taimaut, sprob):
    # zapyt створено лише раз: усі спроби однієї операції мають той самий ключ.
    for n in range(1, sprob + 1):
        try:
            return poslaty(port, zapyt, taimaut), n
        except (OSError, json.JSONDecodeError) as e:
            if n == sprob:
                raise SprobyVycherpano(n, e) from e
            time.sleep(0.2 * 2 ** (n - 1))



def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=50007,
                   help="50007 — напряму до служби, 50010 — через ненадійну мережу")
    p.add_argument("--kilkist", type=int, default=10, help="скільки замірів надіслати")
    p.add_argument("--taimaut", type=float, default=None,
                   help="секунд на спробу; без нього клієнт чекає скільки завгодно")
    p.add_argument("--sprob", type=int, default=1, help="скільки разів пробувати кожен запис")
    p.add_argument("--kliuch", action="store_true",
                   help="додавати ключ ідемпотентності — служба не порахує повтор двічі")
    p.add_argument("--port-stanu", type=int, default=50007, help="прямий порт служби для незалежної перевірки")
    args = p.parse_args()
    if args.kilkist < 1 or args.sprob < 1 or (args.taimaut is not None and args.taimaut <= 0):
        p.error("кількість, число спроб та заданий таймаут мають бути додатними")

    print(f"[клієнт] порт {args.port} · таймаут {args.taimaut} · спроб {args.sprob}"
          f" · ключ {'так' if args.kliuch else 'ні'}")
    nadislano = 0
    pomylok = 0
    povtoriv = 0
    t_start = time.perf_counter()

    for i in range(args.kilkist):
        zapys = {"rozmir": "1200x800", "chas": round(0.15 + i * 0.01, 3)}
        zapyt = {"dia": "dodaty", "zapys": zapys}
        if args.kliuch:
            zapyt["kliuch"] = str(uuid.uuid4())
        t0 = time.perf_counter()
        try:
            vidpovid, sprob = poslaty_z_povtoramy(args.port, zapyt, args.taimaut, args.sprob)
            povtoriv += sprob - 1
            nadislano += 1
            print(f"  {i + 1:>3}. {vidpovid} · {1000 * (time.perf_counter() - t0):.0f} мс"
                  + (f" · спроб {sprob}" if sprob > 1 else ""))
        except SprobyVycherpano as e:
            povtoriv += e.sprob - 1
            pomylok += 1
            print(f"  {i + 1:>3}. ❌ {type(e).__name__}: {e}"
                  f" · {1000 * (time.perf_counter() - t0):.0f} мс")

    zagalom = time.perf_counter() - t_start
    print(f"\n[клієнт] надіслано успішно {nadislano} з {args.kilkist}"
          f" · помилок {pomylok} · зайвих спроб {povtoriv} · разом {zagalom:.4f} с")

    # головне питання теми: а скільки служба нарахувала насправді?
    try:
        stan = poslaty(args.port_stanu, {"dia": "stan"}, 5)
        print(f"[служба] у журналі записів: {stan['vsogo']}"
              f" · унікальних ключів: {stan['unikalnyh_kliuchiv']}")
        if stan["vsogo"] > args.kilkist:
            print(f"⚠️  ДУБЛІКАТИ: служба записала {stan['vsogo']} замість {args.kilkist} —"
                  f" повтори порахувались як нові записи ({stan['vsogo'] - args.kilkist} зайвих)")
        elif stan["vsogo"] > nadislano:
            print(f"⚠️  НЕВИЗНАЧЕНІСТЬ: служба прийняла {stan['vsogo']}, а клієнт упевнений"
                  f" лише в {nadislano}. Загубились ВІДПОВІДІ, а не дані —"
                  f" клієнт просто не знає, що сталось")
        elif stan["vsogo"] < args.kilkist:
            print(f"⚠️  ВТРАТИ: {args.kilkist - stan['vsogo']} записів не дійшли")
        else:
            print("✔ рівно стільки, скільки надсилали")
    except OSError as e:
        print("[клієнт] стан служби не дізнатись:", e)


if __name__ == "__main__":
    main()
