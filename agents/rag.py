"""RAG minimal sans dépendance : recherche BM25 dans la mémoire.

Sert à l'Analyste (cas validés d'exigences similaires = exemples) et au Générateur
(erreurs passées de l'IA proches du cas à automatiser = leçons).
"""
import math
import re
import unicodedata
from collections import Counter

STOPWORDS = set("""le la les un une des du de d l et ou à a au aux en dans par pour sur avec sans
est sont être ce cette ces qui que quand si ne pas plus doit renvoie retourne son sa ses
the of to and or is""".split())


def tokenize(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return [t for t in re.findall(r"[a-z0-9_]+", text) if len(t) > 1 and t not in STOPWORDS]


class BM25:
    def __init__(self, documents, k1=1.5, b=0.75):
        self.docs = [tokenize(d) for d in documents]
        self.k1, self.b = k1, b
        self.avgdl = sum(map(len, self.docs)) / len(self.docs) if self.docs else 0
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query):
        q = tokenize(query)
        out = []
        for doc in self.docs:
            tf = Counter(doc)
            s = 0.0
            for t in q:
                if t in tf:
                    num = tf[t] * (self.k1 + 1)
                    den = tf[t] + self.k1 * (1 - self.b + self.b * len(doc) / (self.avgdl or 1))
                    s += self.idf.get(t, 0) * num / den
            out.append(s)
        return out


def case_text(case):
    steps = " ".join(f"{s.get('action', '')} {s.get('expected', '')}" for s in case.get("steps", []))
    return f"{case.get('title', '')} {case.get('type', '')} {steps} {case.get('expected_result', '')}"


def similar_cases(query, records, k=4, exclude_requirement=None, min_score=1.0):
    """records : lignes de memory/validated_cases.jsonl. Renvoie [(score, record)]."""
    pool = [r for r in records if r["requirement_id"] != exclude_requirement]
    if not pool:
        return []
    scores = BM25([case_text(r["case"]) for r in pool]).scores(query)
    ranked = sorted(zip(scores, pool), key=lambda x: -x[0])
    return [(round(s, 2), r) for s, r in ranked[:k] if s >= min_score]


def relevant_errors(query, records, k=5):
    if not records:
        return []
    scores = BM25([f"{r['category']} {r['lesson']} {r.get('evidence', '')}" for r in records]).scores(query)
    seen, out = set(), []
    for s, r in sorted(zip(scores, records), key=lambda x: -x[0]):
        if r["lesson"] not in seen:
            seen.add(r["lesson"])
            out.append((round(s, 2), r))
        if len(out) >= k:
            break
    return out
