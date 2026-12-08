import re
import unicodedata
from collections import Counter

from PySide6.QtPdf import QPdfDocument


def read_pdf(path):
    document = QPdfDocument()
    error = document.load(str(path))
    if error != QPdfDocument.Error.None_:
        raise ValueError
    try:
        return [document.getAllText(index).text().strip() for index in range(document.pageCount())]
    finally:
        document.close()


def search_words(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    words = set(re.findall(r"\b[\w-]{2,}\b", plain))
    for run in re.findall(r"[\u3040-\u30ff\u3400-\u9fff]+", plain):
        words.update(run[index:index + 2] for index in range(len(run) - 1))
    return words


def select_passages(pages, question, budget=5200):
    query = search_words(question)
    ranked = []
    size = min(620, max(1, budget - 30))
    overlap = min(100, size // 4)
    frequency = Counter()
    for page, text in enumerate(pages, 1):
        normalized = " ".join(text.split())
        end = 0
        while end < len(normalized):
            start = max(end - overlap, 0)
            end = start + size
            passage = normalized[start:end]
            matches = query & search_words(passage)
            frequency.update(matches)
            ranked.append((matches, page, passage))
    ranked.sort(key=lambda item: sum(1 / frequency[word] for word in sorted(item[0])), reverse=True)
    chosen = []
    for _, page, passage in ranked:
        if budget < len(passage) + 30:
            continue
        chosen.append((page, passage))
        budget -= len(passage) + 30
    return chosen
