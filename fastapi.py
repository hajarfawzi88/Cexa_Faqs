from fastapi import FastAPI, Request
from elasticsearch import Elasticsearch
from datetime import datetime

app = FastAPI()
es = Elasticsearch("http://localhost:9200")

INDEX_NAME = "faq_index"


@app.post("/api/faq-sheet-initial-sync")
async def faq_sheet_initial_sync(request: Request):
    payload = await request.json()

    faqs = payload.get("faqs", [])
    indexed_count = 0
    deleted_count = 0
    skipped_count = 0

    for item in faqs:
        faq = item.get("faq", {})
        sheet_name = item.get("sheet_name", "")
        row_number = item.get("row_number")

        faq_id = str(faq.get("faq_id") or f"{sheet_name}_row_{row_number}").strip()
        question = str(faq.get("question", "")).strip()
        answer = str(faq.get("answer", "")).strip()
        keywords = str(faq.get("keywords", "")).strip()
        status = str(faq.get("status", "active")).lower().strip()
        priority = str(faq.get("priority", "")).strip()

        if not question and not answer:
            skipped_count += 1
            continue

        elastic_id = f"{sheet_name}__{faq_id}"

        if status != "active":
            es.delete(index=INDEX_NAME, id=elastic_id, ignore=[404])
            deleted_count += 1
            continue

        embedding_text = f"""
        Sheet: {sheet_name}
        Question: {question}
        Answer: {answer}
        Keywords: {keywords}
        Priority: {priority}
        """

        # Replace this with your real embedding model
        embedding = create_embedding(embedding_text)

        es.index(
            index=INDEX_NAME,
            id=elastic_id,
            document={
                "faq_id": faq_id,
                "sheet_name": sheet_name,
                "row_number": row_number,
                "question": question,
                "answer": answer,
                "keywords": [
                    k.strip() for k in keywords.split(",") if k.strip()
                ],
                "status": status,
                "priority": priority,
                "embedding_text": embedding_text.strip(),
                "embedding": embedding,
                "source": "google_sheet",
                "spreadsheet_id": item.get("spreadsheet_id"),
                "spreadsheet_name": item.get("spreadsheet_name"),
                "last_synced_at": payload.get("timestamp") or datetime.utcnow().isoformat()
            }
        )

        indexed_count += 1

    return {
        "status": "initial_sync_completed",
        "received_rows": len(faqs),
        "indexed": indexed_count,
        "deleted": deleted_count,
        "skipped": skipped_count
    }