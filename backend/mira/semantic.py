"""Semantic retrieval is disabled pending a tested PostgreSQL implementation."""

SEMANTIC_DISABLED = (
    "Semantic retrieval is disabled for this PostgreSQL milestone. The previous "
    "implementation used SQLite SQL and has not been ported or evaluated. "
    "Use Database.search() for timestamp, object and OCR/caption retrieval. "
    "No CLIP model is loaded."
)


class SemanticSearch:
    def __init__(self, db, device='cpu'):
        raise NotImplementedError(SEMANTIC_DISABLED)

    def index(self):
        raise NotImplementedError(SEMANTIC_DISABLED)

    def search(self, text, limit=10, start=None, end=None, stream=None):
        raise NotImplementedError(SEMANTIC_DISABLED)
