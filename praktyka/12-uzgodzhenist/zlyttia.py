"""Злиття версій для локального стенда практичної 12.

Основа і формат версій: викладацький шаблон duban-r/rspo-2026-template.
У журналі записи незмінні; ключ запису — його id.
"""


def obyednaty(mia, chuzha):
    """об'єднання незмінних записів за id; для інших значень — LWW"""
    if mia is None:
        return chuzha
    if chuzha is None:
        return mia
    novisha = max(mia, chuzha, key=lambda v: (v["ts"], v["vuzol"]))
    if not isinstance(mia["znach"], list) or not isinstance(chuzha["znach"], list):
        return novisha

    za_id = {}
    for zapys in (*mia["znach"], *chuzha["znach"]):
        id_zapysu = zapys["id"]
        poperednii = za_id.get(id_zapysu)
        # За нормального формату однаковий id — той самий незмінний запис.
        # Якщо дані суперечать формату, вибір теж не залежить від порядку реплік.
        if poperednii is None or (
            zapys["vuzol"], zapys["tekst"]
        ) > (poperednii["vuzol"], poperednii["tekst"]):
            za_id[id_zapysu] = zapys
    return {**novisha, "znach": [za_id[i] for i in sorted(za_id)]}
