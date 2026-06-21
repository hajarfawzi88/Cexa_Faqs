from openai import AzureOpenAI, AsyncAzureOpenAI
# ========================================================================================================
# Initialize Azure OpenAI Client
# ========================================================================================================
client = AsyncAzureOpenAI(
    azure_endpoint="https://cexa-66.openai.azure.com/",
    azure_deployment="text-embedding-3-large",
    api_key=os.getenv("AZURE_OPENAI_API_KEY"),
    api_version="2023-05-15",
)
async def embed_messages(texts):
    resp = await client.embeddings.create(
        model="text-embedding-3-small",
        input=texts
    )
    return [r.embedding for r in resp.data]

async def main():  
    print(await embed_messages(["Hello, how are you?", "I am fine, thank you!"])) 

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())