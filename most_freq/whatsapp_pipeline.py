


# """
# FAQ Pipeline — WhatsApp Logs
# Extract → Embed → Cluster (HDBSCAN) → Summarize → Save JSON

# Requirements:
#     pip install requests openai hdbscan scikit-learn numpy python-dotenv

# """

# import os
# import json
# import re
# import asyncio
# import logging
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any

# import hdbscan
# import numpy as np
# import requests
# from dotenv import load_dotenv
# from openai import AsyncAzureOpenAI
# from sklearn.metrics.pairwise import cosine_similarity


# # ─── Setup ────────────────────────────────────────────────────────────────────

# load_dotenv()

# logging.basicConfig(
#     level=logging.INFO,
#     format="%(asctime)s  %(levelname)s  %(message)s",
# )
# log = logging.getLogger(__name__)


# # ─── Configuration ────────────────────────────────────────────────────────────

# AZURE_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
# AZURE_API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
# AZURE_API_VERSION = os.getenv(
#     "AZURE_OPENAI_API_VERSION",
#     "2024-10-21",
# )

# EMBED_MODEL = os.getenv(
#     "AZURE_OPENAI_DEPLOYMENT_EMBED",
#     "text-embedding-3-large",
# )

# CHAT_MODEL = os.getenv(
#     "AZURE_OPENAI_DEPLOYMENT_CHAT",
#     "gpt-4o-mini",
# )

# LOGS_URL = os.getenv(
#     "LOGS_API_URL",
#     "https://cexa.northeurope.cloudapp.azure.com/5006/whatsapp_messages",
# )


# def validate_config() -> None:
#     """Validate required environment variables before starting."""

#     missing = []

#     if not AZURE_ENDPOINT:
#         missing.append("AZURE_OPENAI_ENDPOINT")

#     if not AZURE_API_KEY:
#         missing.append("AZURE_OPENAI_API_KEY")

#     if missing:
#         raise EnvironmentError(
#             "Missing required environment variables: "
#             + ", ".join(missing)
#         )


# validate_config()


# client = AsyncAzureOpenAI(
#     azure_endpoint=AZURE_ENDPOINT,
#     api_key=AZURE_API_KEY,
#     api_version=AZURE_API_VERSION,
#     timeout=60.0,
#     max_retries=3,
# )


# # Limit simultaneous chat requests to avoid rate-limit problems.
# SUMMARY_CONCURRENCY = 5
# summary_semaphore = asyncio.Semaphore(SUMMARY_CONCURRENCY)


# # Short greetings and noise patterns to discard.
# NOISE_RE = re.compile(
#     r"^(هلو|هاي|ايه|اهلا|أهلا|سلام|hi|hello|ok|okay|تمام|شكرا|شكراً|"
#     r"thanks?|bye|مع السلامة|👍|😊|🙏)[\s!؟?,.]*$",
#     re.IGNORECASE | re.UNICODE,
# )


# # ─── Stage 1: Extract ─────────────────────────────────────────────────────────

# def _request_messages(
#     start_date: str,
#     end_date: str,
# ) -> list[dict[str, Any]]:
#     """
#     Perform the synchronous HTTP request.

#     This function is called using asyncio.to_thread().
#     """

#     response = requests.get(
#         LOGS_URL,
#         params={
#             "start_date": start_date,
#             "end_date": end_date,
#         },
#         timeout=30,
#     )

#     response.raise_for_status()
#     data = response.json()

#     if not isinstance(data, list):
#         raise ValueError(
#             "The logs API response must be a JSON list, "
#             f"but received {type(data).__name__}."
#         )

#     return data


# async def fetch_user_messages(
#     start_date: str = "2026-01-01",
#     end_date: str = "2026-12-31",
# ) -> list[dict[str, Any]]:
#     """Fetch all messages asynchronously and keep real user messages."""

#     log.info("Fetching logs from API …")

#     try:
#         # requests is synchronous, so run it in a separate thread.
#         all_msgs = await asyncio.to_thread(
#             _request_messages,
#             start_date,
#             end_date,
#         )

#     except requests.RequestException as exc:
#         log.error("Failed to fetch logs: %s", exc)
#         raise

#     except (ValueError, TypeError) as exc:
#         log.error("Invalid response from logs API: %s", exc)
#         raise

#     user_msgs: list[dict[str, Any]] = []
#     seen: set[str] = set()

#     for message in all_msgs:
#         if not isinstance(message, dict):
#             continue

#         sender = str(message.get("messages_sender") or "")
#         text = str(message.get("message_text") or "").strip()

#         # Drop agent messages.
#         if sender.startswith("agent_"):
#             continue

#         # Drop empty and very short messages.
#         if len(text) < 8:
#             continue

#         # Drop greetings and noise.
#         if NOISE_RE.fullmatch(text):
#             continue

#         # Use normalized text for deduplication.
#         normalized_text = " ".join(text.casefold().split())

#         if normalized_text in seen:
#             continue

#         seen.add(normalized_text)

#         user_msgs.append(
#             {
#                 "text": text,
#                 "meta": message,
#             }
#         )

#     log.info(
#         "Kept %d user messages after filtering from %d total",
#         len(user_msgs),
#         len(all_msgs),
#     )

#     return user_msgs


# # ─── Stage 2: Embed ───────────────────────────────────────────────────────────

# async def embed_texts(
#     texts: list[str],
#     batch_size: int = 100,
# ) -> np.ndarray:
#     """Embed texts asynchronously using Azure OpenAI."""

#     if not texts:
#         return np.empty((0, 0), dtype=np.float32)

#     all_embeddings: list[list[float]] = []

#     for start in range(0, len(texts), batch_size):
#         batch = texts[start : start + batch_size]

#         log.info(
#             "Embedding batch %d–%d …",
#             start,
#             start + len(batch) - 1,
#         )

#         response = await client.embeddings.create(
#             model=EMBED_MODEL,
#             input=batch,
#         )

#         ordered_data = sorted(
#             response.data,
#             key=lambda item: item.index,
#         )

#         batch_embeddings = [
#             item.embedding
#             for item in ordered_data
#         ]

#         if len(batch_embeddings) != len(batch):
#             raise RuntimeError(
#                 "The number of returned embeddings does not match "
#                 "the number of input messages."
#             )

#         all_embeddings.extend(batch_embeddings)

#     return np.asarray(all_embeddings, dtype=np.float32)


# # ─── Stage 3: Cluster ─────────────────────────────────────────────────────────

# def cluster_embeddings_sync(
#     embeddings: np.ndarray,
#     min_cluster_size: int = 2,
# ) -> np.ndarray:
#     """Synchronous HDBSCAN implementation."""

#     if len(embeddings) < min_cluster_size:
#         log.warning(
#             "Only %d embeddings were provided, fewer than "
#             "min_cluster_size=%d.",
#             len(embeddings),
#             min_cluster_size,
#         )

#         return np.full(
#             len(embeddings),
#             -1,
#             dtype=int,
#         )

#     log.info(
#         "Clustering %d embeddings with HDBSCAN "
#         "(min_cluster_size=%d) …",
#         len(embeddings),
#         min_cluster_size,
#     )

#     clusterer = hdbscan.HDBSCAN(
#         min_cluster_size=min_cluster_size,
#         min_samples=2,
#         metric="euclidean",
#         cluster_selection_method="eom",
#     )

#     labels = clusterer.fit_predict(embeddings)

#     cluster_ids = set(labels)
#     number_of_clusters = len(cluster_ids) - (
#         1 if -1 in cluster_ids else 0
#     )
#     number_of_noise_points = int(np.sum(labels == -1))

#     log.info(
#         "Found %d clusters and %d noise points",
#         number_of_clusters,
#         number_of_noise_points,
#     )

#     return labels


# async def cluster_embeddings(
#     embeddings: np.ndarray,
#     min_cluster_size: int = 2,
# ) -> np.ndarray:
#     """Run CPU-intensive HDBSCAN without blocking the event loop."""

#     return await asyncio.to_thread(
#         cluster_embeddings_sync,
#         embeddings,
#         min_cluster_size,
#     )


# def get_cluster_centroid_indices(
#     embeddings: np.ndarray,
#     labels: np.ndarray,
#     cluster_id: int,
#     top_k: int = 8,
# ) -> list[int]:
#     """Return indices nearest to the cluster centroid."""

#     indices = np.where(labels == cluster_id)[0]

#     if len(indices) == 0:
#         return []

#     cluster_embeddings_array = embeddings[indices]

#     centroid = cluster_embeddings_array.mean(
#         axis=0,
#         keepdims=True,
#     )

#     similarities = cosine_similarity(
#         centroid,
#         cluster_embeddings_array,
#     )[0]

#     top_local_indices = similarities.argsort()[::-1][:top_k]

#     return indices[top_local_indices].tolist()


# # ─── Stage 4: Summarize ──────────────────────────────────────────────────────

# async def summarize_cluster(
#     messages: list[str],
# ) -> dict[str, Any]:
#     """Generate a canonical FAQ from a cluster."""

#     if not messages:
#         return {
#             "question": "",
#             "keywords": [],
#         }

#     sample = messages[:10]

#     numbered_messages = "\n".join(
#         f"{index + 1}. {message}"
#         for index, message in enumerate(sample)
#     )

#     prompt = f"""
# أنت محلل لمحادثات دعم العملاء، وتعمل على رسائل WhatsApp
# بالعربية والإنجليزية.

# إليك {len(sample)} رسائل من عملاء يسألون عن موضوع متشابه:

# {numbered_messages}

# المطلوب:

# 1. صغ سؤالاً واضحاً بالعربية يلخص استفسار العملاء.
# 2. اكتب إجابة عربية مختصرة ومفيدة من جملتين أو ثلاث.
# 3. اقترح كلمات مفتاحية مناسبة بالعربية والإنجليزية.

# أرجع JSON صالحاً فقط بالشكل التالي:

# {{
#   "question": "السؤال",
#   "keywords": ["كلمة عربية", "English keyword"]
# }}
# """.strip()

#     try:
#         async with summary_semaphore:
#             response = await client.chat.completions.create(
#                 model=CHAT_MODEL,
#                 messages=[
#                     {
#                         "role": "system",
#                         "content": (
#                             "أنت متخصص في إنشاء أسئلة دعم "
#                             "العملاء. أرجع JSON صالحاً فقط."
#                         ),
#                     },
#                     {
#                         "role": "user",
#                         "content": prompt,
#                     },
#                 ],
#                 temperature=0.3,
#                 max_tokens=400,
#                 response_format={"type": "json_object"},
#             )

#         raw = response.choices[0].message.content

#         if not raw:
#             raise ValueError("The model returned empty content.")

#         parsed = json.loads(raw)

#         return {
#             "question": str(parsed.get("question") or "").strip(),
#             "keywords": parsed.get("keywords", []),
#         }

#     except (json.JSONDecodeError, ValueError, KeyError) as exc:
#         log.warning(
#             "Could not parse FAQ response: %s",
#             exc,
#         )

#         return {
#             "question": messages[0],
#             "keywords": [],
#         }

#     except Exception as exc:
#         log.exception(
#             "Failed to summarize cluster: %s",
#             exc,
#         )

#         return {
#             "question": messages[0],
#             "keywords": [],
#         }


# async def summarize_single_cluster(
#     cluster_id: int,
#     texts: list[str],
#     embeddings: np.ndarray,
#     labels: np.ndarray,
# ) -> dict[str, Any]:
#     """Prepare and summarize one cluster."""

#     representative_indices = get_cluster_centroid_indices(
#         embeddings=embeddings,
#         labels=labels,
#         cluster_id=cluster_id,
#         top_k=8,
#     )

#     representative_messages = [
#         texts[index]
#         for index in representative_indices
#     ]

#     all_cluster_messages = [
#         text
#         for text, label in zip(texts, labels)
#         if label == cluster_id
#     ]

#     log.info(
#         "Cluster %d: %d messages, summarizing …",
#         cluster_id,
#         len(all_cluster_messages),
#     )

#     summary = await summarize_cluster(
#         representative_messages
#     )

#     return {
#         "cluster_id": int(cluster_id),
#         "message_count": len(all_cluster_messages),
#         "question": summary.get("question", ""),
#         "keywords": summary.get("keywords", []),
#         "sample_messages": representative_messages[:3],
#     }


# # ─── Stage 5: Similarity Search ───────────────────────────────────────────────

# async def find_similar_faqs(
#     query: str,
#     faq_embeddings: np.ndarray,
#     faqs: list[dict[str, Any]],
#     top_k: int = 3,
# ) -> list[dict[str, Any]]:
#     """Find FAQs most similar to a new query."""

#     if not faqs or faq_embeddings.size == 0:
#         return []

#     query_embedding = await embed_texts([query])

#     scores = cosine_similarity(
#         query_embedding,
#         faq_embeddings,
#     )[0]

#     actual_top_k = min(top_k, len(faqs))
#     top_indices = scores.argsort()[::-1][:actual_top_k]

#     return [
#         {
#             "faq": faqs[index],
#             "score": float(scores[index]),
#         }
#         for index in top_indices
#     ]


# # ─── JSON Saving ──────────────────────────────────────────────────────────────

# def save_json_sync(
#     output: dict[str, Any],
#     output_path: str,
# ) -> None:
#     """Write JSON output synchronously."""

#     destination = Path(output_path)
#     destination.parent.mkdir(
#         parents=True,
#         exist_ok=True,
#     )

#     with destination.open(
#         "w",
#         encoding="utf-8",
#     ) as file:
#         json.dump(
#             output,
#             file,
#             ensure_ascii=False,
#             indent=2,
#         )


# # ─── Main Pipeline ────────────────────────────────────────────────────────────

# async def run_pipeline(
#     start_date: str = "2026-01-01",
#     end_date: str = "2026-12-31",
#     min_cluster_size: int = 2,
#     output_path: str | None = None,
# ) -> list[dict[str, Any]]:
#     """Run the complete asynchronous FAQ pipeline."""
#     if output_path is None:
#         output_path = f"whatsapp_faqs_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"

#     # 1. Extract
#     messages = await fetch_user_messages(
#         start_date=start_date,
#         end_date=end_date,
#     )

#     if not messages:
#         log.warning(
#             "No messages found. Check the API and date range."
#         )
#         return []

#     texts = [
#         message["text"]
#         for message in messages
#     ]

#     # 2. Embed
#     embeddings = await embed_texts(texts)

#     # 3. Cluster
#     labels = await cluster_embeddings(
#         embeddings=embeddings,
#         min_cluster_size=min_cluster_size,
#     )

#     # 4. Summarize clusters concurrently
#     cluster_ids = sorted(
#         int(cluster_id)
#         for cluster_id in set(labels)
#         if cluster_id != -1
#     )

#     log.info(
#         "Summarizing %d clusters …",
#         len(cluster_ids),
#     )

#     summarization_tasks = [
#         summarize_single_cluster(
#             cluster_id=cluster_id,
#             texts=texts,
#             embeddings=embeddings,
#             labels=labels,
#         )
#         for cluster_id in cluster_ids
#     ]

#     faqs = await asyncio.gather(
#         *summarization_tasks
#     )

#     # Most common FAQs first.
#     faqs.sort(
#         key=lambda faq: faq["message_count"],
#         reverse=True,
#     )

#     output = {
#         "generated_at": datetime.now(
#             timezone.utc
#         ).isoformat(),
#         "date_range": {
#             "start": start_date,
#             "end": end_date,
#         },
#         "total_messages": len(messages),
#         "total_clusters": len(cluster_ids),
#         "noise_messages": int(np.sum(labels == -1)),
#         "faqs": faqs,
#     }

#     # File writing is synchronous, so move it to a worker thread.
#     await asyncio.to_thread(
#         save_json_sync,
#         output,
#         output_path,
#     )

#     log.info(
#         "Saved %d FAQs → %s",
#         len(faqs),
#         output_path,
#     )

#     return faqs


# # ─── Similarity Search Demo ───────────────────────────────────────────────────

# def load_json_sync(
#     faqs_path: str,
# ) -> dict[str, Any]:
#     """Load JSON synchronously."""

#     with open(
#         faqs_path,
#         encoding="utf-8",
#     ) as file:
#         return json.load(file)


# async def demo_search(
#     faqs_path: str = "faqs_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json",
#     query: str = "كيف أتابع طلبي؟",
# ) -> None:
#     """Demonstrate asynchronous FAQ similarity search."""

#     data = await asyncio.to_thread(
#         load_json_sync,
#         faqs_path,
#     )

#     faqs = data.get("faqs", [])

#     if not faqs:
#         log.warning("No FAQs exist in %s", faqs_path)
#         return

#     faq_questions = [
#         faq["question"]
#         for faq in faqs
#         if faq.get("question")
#     ]

#     if not faq_questions:
#         log.warning("No valid FAQ questions were found.")
#         return

#     faq_embeddings = await embed_texts(
#         faq_questions
#     )

#     results = await find_similar_faqs(
#         query=query,
#         faq_embeddings=faq_embeddings,
#         faqs=faqs,
#         top_k=3,
#     )

#     print(f"\n Query: {query}\n")

#     for result in results:
#         faq = result["faq"]

#         print(
#             f"  [{result['score']:.3f}] "
#             f"{faq['question']}"
#         )



# # ─── Program Entry Point ──────────────────────────────────────────────────────

# async def main() -> None:
#     try:
#         await run_pipeline(
#             start_date="2026-01-01",
#             end_date="2026-12-31",
#             min_cluster_size=2,
            
#         )

#         # Uncomment to test after creating faqs.json.
#         # await demo_search(
#         #     faqs_path="faqs.json",
#         #     query="كيف أتابع طلبي؟",
#         # )

#     finally:
#         await client.close()


# if __name__ == "__main__":
#     asyncio.run(main())
"""
FAQ Pipeline — WhatsApp Logs
Extract → Filter → Embed → Cluster (HDBSCAN) → Summarize → Save JSON

Requirements:
    pip install requests openai hdbscan scikit-learn numpy python-dotenv

"""

import os
import json
import re
import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import hdbscan
import numpy as np
import requests
from dotenv import load_dotenv
from openai import AsyncAzureOpenAI
from sklearn.metrics.pairwise import cosine_similarity


# ─── Setup ────────────────────────────────────────────────────────────────────

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
)
log = logging.getLogger(__name__)


# ─── Configuration ────────────────────────────────────────────────────────────

AZURE_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
AZURE_API_VERSION = os.getenv(
    "AZURE_OPENAI_API_VERSION",
    "2024-10-21",
)

EMBED_MODEL = os.getenv(
    "AZURE_OPENAI_DEPLOYMENT_EMBED",
    "text-embedding-3-large",
)

CHAT_MODEL = os.getenv(
    "AZURE_OPENAI_DEPLOYMENT_CHAT",
    "gpt-4o-mini",
)

LOGS_URL = os.getenv(
    "LOGS_API_URL",
    "https://cexa.northeurope.cloudapp.azure.com/5006/whatsapp_messages",
)


def validate_config() -> None:
    """Validate required environment variables before starting."""

    missing = []

    if not AZURE_ENDPOINT:
        missing.append("AZURE_OPENAI_ENDPOINT")

    if not AZURE_API_KEY:
        missing.append("AZURE_OPENAI_API_KEY")

    if missing:
        raise EnvironmentError(
            "Missing required environment variables: "
            + ", ".join(missing)
        )


validate_config()


client = AsyncAzureOpenAI(
    azure_endpoint=AZURE_ENDPOINT,
    api_key=AZURE_API_KEY,
    api_version=AZURE_API_VERSION,
    timeout=60.0,
    max_retries=3,
)


# Limit simultaneous chat requests to avoid rate-limit problems.
SUMMARY_CONCURRENCY = 5
summary_semaphore = asyncio.Semaphore(SUMMARY_CONCURRENCY)


# How many representative messages per cluster to show the summarizer LLM.
# Larger sample = fewer "noise sample looked weird so we dropped 200 real
# messages" mistakes, at the cost of a few more tokens per call.
CLUSTER_SAMPLE_SIZE = 28


# Short greetings / acks / noise patterns to discard outright.
NOISE_RE = re.compile(
    r"^(|الو|هلو|هاي|ايه|اهلا|أهلا|سلام|hi|hello|ok|okay|تمام|شكرا|شكراً|"
    r"thanks?|bye|مع السلامة|👍|😊|🙏)[\s!؟?,.]*$",
    re.IGNORECASE | re.UNICODE,
)

# Phrases that are pure acknowledgment / refusal / disinterest — never a
# real inquiry even if they happen to contain other words.
ACK_OR_REFUSAL_RE = re.compile(
    r"^(تمام|اوكي|أوكي|ok|okay|أيوه|ايوه|نعم|لا|خلاص|لا شكرا|لا شكراً|"
    r"مش عايز(ة)?( أعرف)?|سامعني\??|سامعينى\??|تسمعني\??|اسكتي|"
    r"مش مهتم(ة)?|كفاية|بس|حاضر)[\s!؟?,.]*$",
    re.IGNORECASE | re.UNICODE,
)

# Arabic + English interrogative markers. A message must contain a "?" or
# one of these to even be considered a candidate question.
QUESTION_MARKERS = [
    "؟", "?",
    "ازاي", "إزاي", "كيف", "ليه", "لماذا", "فين", "وين", "امتى", "إمتى",
    "متى", "كام", "بكام", "قديه", "قد ايه", "هل", "ينفع", "ممكن", "ايه",
    "إيه", "اية", "إية", "مين", "من فين", "بكم", "وقتها", "أد ايه",
    "how", "what", "when", "where", "why", "which", "who", "price",
    "cost", "available", "can i", "do you", "does it", "is there",
]

# Minimum number of Arabic/Latin word-tokens a message needs to even be
# considered — kills 1-2 word fragments that slipped past NOISE_RE.
MIN_WORD_COUNT = 3


def is_likely_question(text: str) -> bool:
    """
    Cheap, zero-cost heuristic gate run BEFORE embedding.

    Purpose: avoid paying for embeddings (and later, clustering +
    summarization) on messages that are almost certainly not real
    inquiries. This is intentionally conservative — false negatives
    (dropping a real question) are cheap to notice and tune later;
    false positives are what we're trying to eliminate, since they're
    the ones currently wasting embed calls and cluster slots.
    """

    normalized = text.strip()

    if not normalized:
        return False

    if ACK_OR_REFUSAL_RE.fullmatch(normalized):
        return False

    word_count = len(normalized.split())

    if word_count < MIN_WORD_COUNT:
        return False

    lowered = normalized.casefold()

    has_marker = any(
        marker in lowered
        for marker in QUESTION_MARKERS
    )

    if not has_marker:
        return False

    return True


# ─── Stage 1: Extract ─────────────────────────────────────────────────────────

def _request_messages(
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    """
    Perform the synchronous HTTP request.

    This function is called using asyncio.to_thread().
    """

    response = requests.get(
        LOGS_URL,
        params={
            "start_date": start_date,
            "end_date": end_date,
        },
        timeout=30,
    )

    response.raise_for_status()
    data = response.json()

    if not isinstance(data, list):
        raise ValueError(
            "The logs API response must be a JSON list, "
            f"but received {type(data).__name__}."
        )

    return data


async def fetch_user_messages(
    start_date: str = "2026-01-01",
    end_date: str = "2026-12-31",
) -> list[dict[str, Any]]:
    """Fetch all messages asynchronously and keep real, question-like user messages."""

    log.info("Fetching logs from API …")

    try:
        # requests is synchronous, so run it in a separate thread.
        all_msgs = await asyncio.to_thread(
            _request_messages,
            start_date,
            end_date,
        )

    except requests.RequestException as exc:
        log.error("Failed to fetch logs: %s", exc)
        raise

    except (ValueError, TypeError) as exc:
        log.error("Invalid response from logs API: %s", exc)
        raise

    user_msgs: list[dict[str, Any]] = []
    seen: set[str] = set()

    dropped_agent = 0
    dropped_noise = 0
    dropped_not_question = 0
    dropped_duplicate = 0

    for message in all_msgs:
        if not isinstance(message, dict):
            continue

        # WhatsApp log shape: sender field is "messages_sender", and
        # agent-authored messages use an "agent_" prefix rather than a
        # plain "agent" value, so the check has to match that contract.
        sender = str(message.get("messages_sender") or "")
        text = str(message.get("message_text") or "").strip()

        # Drop agent messages.
        if sender.startswith("agent_"):
            dropped_agent += 1
            continue

        # Drop empty and very short messages. WhatsApp text tends to be
        # noisier/shorter than call transcripts, so this floor stays
        # higher (8) than the calls pipeline's floor (2) — it's doing
        # useful work here, not redundant with is_likely_question().
        if len(text) < 8:
            continue

        # Drop greetings and noise.
        if NOISE_RE.fullmatch(text):
            dropped_noise += 1
            continue

        # Drop anything that doesn't look like a real inquiry. This is the
        # key gate that keeps junk out of the (expensive) embed/cluster
        # stages entirely, rather than discovering it's junk after
        # clustering and summarizing it anyway.
        if not is_likely_question(text):
            dropped_not_question += 1
            continue

        # Use normalized text for deduplication.
        normalized_text = " ".join(text.casefold().split())

        if normalized_text in seen:
            dropped_duplicate += 1
            continue

        seen.add(normalized_text)

        user_msgs.append(
            {
                "text": text,
                "meta": message,
            }
        )

    log.info(
        "Kept %d user messages after filtering from %d total "
        "(dropped: %d agent, %d noise, %d non-question, %d duplicate)",
        len(user_msgs),
        len(all_msgs),
        dropped_agent,
        dropped_noise,
        dropped_not_question,
        dropped_duplicate,
    )

    return user_msgs


# ─── Stage 2: Embed ───────────────────────────────────────────────────────────

async def embed_texts(
    texts: list[str],
    batch_size: int = 100,
) -> np.ndarray:
    """Embed texts asynchronously using Azure OpenAI."""

    if not texts:
        return np.empty((0, 0), dtype=np.float32)

    all_embeddings: list[list[float]] = []

    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]

        log.info(
            "Embedding batch %d–%d …",
            start,
            start + len(batch) - 1,
        )

        response = await client.embeddings.create(
            model=EMBED_MODEL,
            input=batch,
        )

        ordered_data = sorted(
            response.data,
            key=lambda item: item.index,
        )

        batch_embeddings = [
            item.embedding
            for item in ordered_data
        ]

        if len(batch_embeddings) != len(batch):
            raise RuntimeError(
                "The number of returned embeddings does not match "
                "the number of input messages."
            )

        all_embeddings.extend(batch_embeddings)

    return np.asarray(all_embeddings, dtype=np.float32)


# ─── Stage 3: Cluster ─────────────────────────────────────────────────────────

def cluster_embeddings_sync(
    embeddings: np.ndarray,
    min_cluster_size: int = 2,
) -> np.ndarray:
    """Synchronous HDBSCAN implementation."""

    if len(embeddings) < min_cluster_size:
        log.warning(
            "Only %d embeddings were provided, fewer than "
            "min_cluster_size=%d.",
            len(embeddings),
            min_cluster_size,
        )

        return np.full(
            len(embeddings),
            -1,
            dtype=int,
        )

    log.info(
        "Clustering %d embeddings with HDBSCAN "
        "(min_cluster_size=%d) …",
        len(embeddings),
        min_cluster_size,
    )

    clusterer = hdbscan.HDBSCAN(
        min_cluster_size=min_cluster_size,
        min_samples=2,
        metric="euclidean",
        cluster_selection_method="eom",
    )

    labels = clusterer.fit_predict(embeddings)

    cluster_ids = set(labels)
    number_of_clusters = len(cluster_ids) - (
        1 if -1 in cluster_ids else 0
    )
    number_of_noise_points = int(np.sum(labels == -1))

    log.info(
        "Found %d clusters and %d noise points (discarded)",
        number_of_clusters,
        number_of_noise_points,
    )

    return labels


async def cluster_embeddings(
    embeddings: np.ndarray,
    min_cluster_size: int = 2,
) -> np.ndarray:
    """Run CPU-intensive HDBSCAN without blocking the event loop."""

    return await asyncio.to_thread(
        cluster_embeddings_sync,
        embeddings,
        min_cluster_size,
    )


def get_cluster_centroid_indices(
    embeddings: np.ndarray,
    labels: np.ndarray,
    cluster_id: int,
    top_k: int = CLUSTER_SAMPLE_SIZE,
) -> list[int]:
    """Return indices nearest to the cluster centroid (up to top_k)."""

    indices = np.where(labels == cluster_id)[0]

    if len(indices) == 0:
        return []

    cluster_embeddings_array = embeddings[indices]

    centroid = cluster_embeddings_array.mean(
        axis=0,
        keepdims=True,
    )

    similarities = cosine_similarity(
        centroid,
        cluster_embeddings_array,
    )[0]

    # top_k can exceed the cluster size; argsort handles that fine since
    # we slice with [:top_k] and numpy just returns everything available.
    top_local_indices = similarities.argsort()[::-1][:top_k]

    return indices[top_local_indices].tolist()


# ─── Stage 4: Summarize ──────────────────────────────────────────────────────

async def summarize_cluster(
    messages: list[str],
) -> dict[str, Any]:
    """Create a FAQ only if the cluster contains a real user inquiry."""

    if not messages:
        return {
            "is_faq": False,
            "question": "",
            "user_intent": "ليس سؤالاً",
            "summary": "",
            "keywords": [],
            "example_phrases": [],
        }

    # Sample is already pre-filtered to be question-like via
    # is_likely_question() at extraction time, and capped at
    # CLUSTER_SAMPLE_SIZE here so a single odd batch can't misjudge a
    # large, genuinely recurring cluster.
    sample = messages[:CLUSTER_SAMPLE_SIZE]

    numbered_messages = "\n".join(
        f"{index + 1}. {message}"
        for index, message in enumerate(sample)
    )

    prompt = f"""
أنت محلل لمحادثات دعم العملاء عبر WhatsApp.

لديك مجموعة من الرسائل التي كتبها المستخدمون.
المطلوب هو استخراج الأسئلة المتكررة فقط التي تصلح كـ FAQ.

الرسائل:

{numbered_messages}

اعتبر المجموعة FAQ فقط إذا كان المستخدمون يسألون فعلاً عن:
- خدمات الشركة
- معلومات عن الشركة
- الأسعار
- طريقة استخدام الخدمة
- معنى خدمة معينة
- كيفية الحصول على مساعدة
- تفاصيل منتج أو خدمة
- الحجز أو الطلب أو المتابعة

لا تعتبرها FAQ إذا كانت:
- تحية فقط مثل: أهلا، مساء الخير
- شكر فقط
- رفض أو عدم اهتمام مثل: مش عايز أعرف، خلاص، لا شكرا
- كلام غير واضح
- تأكيد فقط مثل: تمام، أيوه، نعم
- كلام عام لا يحتوي على سؤال حقيقي عن الخدمة أو الشركة

المطلوب:
1. إذا كانت المجموعة تحتوي على سؤال حقيقي، اجعل is_faq = true.
2. إذا لم تكن سؤالاً حقيقياً، اجعل is_faq = false.
3. إذا كانت FAQ، صغ السؤال بشكل واضح ومختصر بالعربية.
4. لا تكتب إجابة للعميل.
5. أرجع JSON صالحاً فقط.

الشكل المطلوب:

{{
  "is_faq": true,
  "question": "السؤال المتكرر بصيغة واضحة",
  "user_intent": "يسأل",
  "summary": "ملخص قصير لما يسأل عنه المستخدمون",
  "example_phrases": ["مثال من كلام المستخدم", "مثال آخر"],
  "keywords": ["كلمة عربية", "English keyword"]
}}
""".strip()

    try:
        async with summary_semaphore:
            response = await client.chat.completions.create(
                model=CHAT_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "أنت محلل FAQ لمحادثات دعم العملاء عبر WhatsApp. "
                            "استخرج الأسئلة الحقيقية فقط. "
                            "أي تحية أو رفض أو كلام غير واضح يجب أن يكون is_faq=false. "
                            "أرجع JSON صالحاً فقط."
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt,
                    },
                ],
                temperature=0.1,
                max_tokens=500,
                response_format={"type": "json_object"},
            )

        raw = response.choices[0].message.content

        if not raw:
            raise ValueError("The model returned empty content.")

        parsed = json.loads(raw)

        is_faq = bool(parsed.get("is_faq", False))
        question = str(parsed.get("question") or "").strip()
        user_intent = str(parsed.get("user_intent") or "").strip()

        # Extra safety: if there is no clear question, do not keep it.
        if not is_faq or not question:
            return {
                "is_faq": False,
                "question": "",
                "user_intent": user_intent or "ليس سؤالاً",
                "summary": "",
                "example_phrases": parsed.get("example_phrases", []),
                "keywords": [],
            }

        return {
            "is_faq": True,
            "question": question,
            "user_intent": "يسأل",
            "summary": str(parsed.get("summary") or "").strip(),
            "example_phrases": parsed.get("example_phrases", []),
            "keywords": parsed.get("keywords", []),
        }

    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        log.warning("Could not parse FAQ response: %s", exc)

        return {
            "is_faq": False,
            "question": "",
            "user_intent": "خطأ في التحليل",
            "summary": "",
            "example_phrases": messages[:3],
            "keywords": [],
        }

    except Exception as exc:
        log.exception("Failed to summarize cluster: %s", exc)

        return {
            "is_faq": False,
            "question": "",
            "user_intent": "خطأ في التحليل",
            "summary": "",
            "example_phrases": messages[:3],
            "keywords": [],
        }


async def summarize_single_cluster(
    cluster_id: int,
    texts: list[str],
    embeddings: np.ndarray,
    labels: np.ndarray,
) -> dict[str, Any]:
    """Prepare and summarize one cluster."""

    representative_indices = get_cluster_centroid_indices(
        embeddings=embeddings,
        labels=labels,
        cluster_id=cluster_id,
        top_k=CLUSTER_SAMPLE_SIZE,
    )

    representative_messages = [
        texts[index]
        for index in representative_indices
    ]

    all_cluster_messages = [
        text
        for text, label in zip(texts, labels)
        if label == cluster_id
    ]

    log.info(
        "Cluster %d: %d messages total, sampling %d for summarization …",
        cluster_id,
        len(all_cluster_messages),
        len(representative_messages),
    )

    summary = await summarize_cluster(
        representative_messages
    )

    return {
        "cluster_id": int(cluster_id),
        "message_count": len(all_cluster_messages),
        "is_faq": summary.get("is_faq", False),
        "question": summary.get("question", ""),
        "user_intent": summary.get("user_intent", ""),
        "summary": summary.get("summary", ""),
        "example_phrases": summary.get("example_phrases", []),
        "keywords": summary.get("keywords", []),
        "sample_messages": representative_messages[:3],
    }


# ─── Stage 5: Similarity Search ───────────────────────────────────────────────

async def find_similar_faqs(
    query: str,
    faq_embeddings: np.ndarray,
    faqs: list[dict[str, Any]],
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Find FAQs most similar to a new query."""

    if not faqs or faq_embeddings.size == 0:
        return []

    query_embedding = await embed_texts([query])

    scores = cosine_similarity(
        query_embedding,
        faq_embeddings,
    )[0]

    actual_top_k = min(top_k, len(faqs))
    top_indices = scores.argsort()[::-1][:actual_top_k]

    return [
        {
            "faq": faqs[index],
            "score": float(scores[index]),
        }
        for index in top_indices
    ]


# ─── JSON Saving ──────────────────────────────────────────────────────────────

def save_json_sync(
    output: dict[str, Any],
    output_path: str,
) -> None:
    """Write JSON output synchronously."""

    destination = Path(output_path)
    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with destination.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            output,
            file,
            ensure_ascii=False,
            indent=2,
        )


# ─── Main Pipeline ────────────────────────────────────────────────────────────

async def run_pipeline(
    start_date: str = "2026-01-01",
    end_date: str = "2026-12-31",
    min_cluster_size: int = 2,
    output_path: str | None = None,
) -> list[dict[str, Any]]:
    """Run the complete asynchronous FAQ pipeline."""

    if output_path is None:
        output_path = (
            f"whatsapp_faqs_"
            f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
        )

    # 1. Extract (now includes the is_likely_question() pre-filter, so
    #    only candidate inquiries make it past this point).
    messages = await fetch_user_messages(
        start_date=start_date,
        end_date=end_date,
    )

    if not messages:
        log.warning(
            "No question-like messages found. Check the API, date range, "
            "or filtering rules in is_likely_question()."
        )
        return []

    texts = [
        message["text"]
        for message in messages
    ]

    # 2. Embed
    embeddings = await embed_texts(texts)

    # 3. Cluster
    labels = await cluster_embeddings(
        embeddings=embeddings,
        min_cluster_size=min_cluster_size,
    )

    # 4. Summarize clusters concurrently
    cluster_ids = sorted(
        int(cluster_id)
        for cluster_id in set(labels)
        if cluster_id != -1
    )

    log.info(
        "Summarizing %d clusters …",
        len(cluster_ids),
    )

    summarization_tasks = [
        summarize_single_cluster(
            cluster_id=cluster_id,
            texts=texts,
            embeddings=embeddings,
            labels=labels,
        )
        for cluster_id in cluster_ids
    ]

    all_clusters = await asyncio.gather(
        *summarization_tasks
    )

    faqs = [
        cluster
        for cluster in all_clusters
        if cluster.get("is_faq") is True
        and cluster.get("user_intent") == "يسأل"
        and cluster.get("question")
    ]

    faqs.sort(
        key=lambda faq: faq["message_count"],
        reverse=True,
    )

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "date_range": {
            "start": start_date,
            "end": end_date,
        },
        "total_messages": len(messages),
        "total_clusters": len(cluster_ids),
        "noise_messages": int(np.sum(labels == -1)),
        "total_faqs": len(faqs),
        "faqs": faqs,
    }

    # File writing is synchronous, so move it to a worker thread.
    await asyncio.to_thread(
        save_json_sync,
        output,
        output_path,
    )

    log.info(
        "Saved %d FAQs → %s",
        len(faqs),
        output_path,
    )

    return faqs


# ─── Similarity Search Demo ───────────────────────────────────────────────────

def load_json_sync(
    faqs_path: str,
) -> dict[str, Any]:
    """Load JSON synchronously."""

    with open(
        faqs_path,
        encoding="utf-8",
    ) as file:
        return json.load(file)


async def demo_search(
    faqs_path: str,
    query: str = "كيف أتابع طلبي؟",
) -> None:
    """Demonstrate asynchronous FAQ similarity search."""

    data = await asyncio.to_thread(
        load_json_sync,
        faqs_path,
    )

    faqs = data.get("faqs", [])

    if not faqs:
        log.warning("No FAQs exist in %s", faqs_path)
        return

    faq_questions = [
        faq["question"]
        for faq in faqs
        if faq.get("question")
    ]

    if not faq_questions:
        log.warning("No valid FAQ questions were found.")
        return

    faq_embeddings = await embed_texts(
        faq_questions
    )

    results = await find_similar_faqs(
        query=query,
        faq_embeddings=faq_embeddings,
        faqs=faqs,
        top_k=3,
    )

    print(f"\n Query: {query}\n")

    for result in results:
        faq = result["faq"]

        print(
            f"  [{result['score']:.3f}] "
            f"{faq['question']}"
        )


# ─── Program Entry Point ──────────────────────────────────────────────────────

async def main() -> None:
    try:
        await run_pipeline(
            start_date="2026-01-01",
            end_date="2026-12-31",
            min_cluster_size=2,
        )

        # Uncomment to test after a run has produced an output file.
        # await demo_search(
        #     faqs_path="whatsapp_faqs_YYYYMMDDTHHMMSSZ.json",
        #     query="كيف أتابع طلبي؟",
        # )

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
