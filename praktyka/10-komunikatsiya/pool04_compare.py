"""Контроль 4 локальними процесами на тих самих вхідних даних."""
from concurrent.futures import ProcessPoolExecutor
from time import perf_counter
import hashlib
import json
import mandelbrot

def run():
    t0 = perf_counter()
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(mandelbrot.ryadok, range(mandelbrot.H), chunksize=10))
    sec = perf_counter()-t0
    digest = hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]
    print(f"локальний пул: {sec:.3f} с · контрольна сума {digest}")

if __name__=="__main__":
    run()
