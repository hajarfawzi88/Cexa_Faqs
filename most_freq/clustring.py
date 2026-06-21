import hdbscan
import numpy as np
from embedding import embed_messages

def cluster_embeddings(embeddings):
    X = np.array(embeddings)
    clusterer = hdbscan.HDBSCAN(min_cluster_size=2, metric='euclidean')
    labels = clusterer.fit_predict(X)
    return labels  # -1 = noise/outlier

async def main():  
    print(cluster_embeddings(  await embed_messages(["Hello, how are you?", "how are you doing?", "I am fine, thank you!", "What is the weather like?","today is warm","it is a beautiful day","yesterday the weather was nice","what is your name?"])) )

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())