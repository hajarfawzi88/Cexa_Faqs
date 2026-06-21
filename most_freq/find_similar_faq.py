from embedding import embed_messages
import asyncio
from sklearn.metrics.pairwise import cosine_similarity

async def find_similar_faq(query_text, faq_embeddings, faq_list, top_k=3):
    query_emb = await embed_messages([query_text])
    query_emb = query_emb[0]
    scores = cosine_similarity([query_emb], faq_embeddings)[0]
    top_indices = scores.argsort()[::-1][:top_k]
    return [(faq_list[i], float(scores[i])) for i in top_indices]

async def main():
    faq_list = [
        "I forgot my password, i want to reset it",
        "What is the refund policy?",
        "How do I contact support?"
    ]
    #  await here so faq_embeddings is an actual list of vectors
    faq_embeddings = await embed_messages(faq_list)

    results = await find_similar_faq("How can I reset my password?", faq_embeddings, faq_list)
    for faq, score in results:
        print(f"[{score:.4f}] {faq}")

asyncio.run(main())