"""Логічний годинник Лемпорта та векторний годинник для вузлів чату."""
class Lamport:
    def __init__(self):
        self.L = 0

    def vlasna_podiya(self):
        self.L += 1
        return self.L

    def pered_nadsylanniam(self):
        return self.vlasna_podiya()

    def pislia_otrymannia(self, Lm):
        self.L = max(self.L, Lm) + 1
        return self.L


class Vektornyi:
    def __init__(self, imena, ja):
        self.ja = ja
        self.V = dict.fromkeys(imena, 0)

    def vlasna_podiya(self):
        self.V[self.ja] += 1
        return self.V.copy()

    def pered_nadsylanniam(self):
        return self.vlasna_podiya()

    def pislia_otrymannia(self, Vm):
        for i in self.V:
            self.V[i] = max(self.V[i], Vm[i])
        return self.vlasna_podiya()
