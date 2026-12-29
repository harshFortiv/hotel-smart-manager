from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import KnowledgeDocument

def retrieve(db: Session, hotel_id: int, query: str, limit: int = 3):
    docs = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.hotel_id == hotel_id)).all()
    terms = {w.lower().strip(".,?!") for w in query.split() if len(w) > 2}
    scored = []
    for doc in docs:
        haystack = (doc.title + " " + doc.content).lower()
        score = sum(1 for term in terms if term in haystack)
        if score: scored.append((score, doc))
    return [doc for _, doc in sorted(scored, key=lambda x: x[0], reverse=True)[:limit]]
