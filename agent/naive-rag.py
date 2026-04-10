from langchain_core.documents import Document
from langchain_ollama import OllamaLLM, OllamaEmbeddings
from langchain_chroma import Chroma
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser

print("Starting local engines")

# Configure Ollama models
llm = OllamaLLM(model="qwen2.5-coder")
embeddings = OllamaEmbeddings(model="nomic-embed-text")

# simulated some error "Logs".

# print("Loading simulated logs into ChromaDB...")
# logs_simulados = [
#     Document(page_content="[ERROR] CartService: Timeout when connecting to 10.1.0.43:6379"),
#     Document(page_content="[INFO] CartService: Initializing user cache 4839"),
#     Document(page_content="[ERROR] Frontend: Could not render shopping cart, error 500.")
# ]



#-----
# 2. We load the REAL LOG extracted from the fault injection
print("2. Loading real log from Kubernetes into ChromaDB...")

log_real = """
HTTP Status: 500 Internal Server Error
rpc error: code = FailedPrecondition desc = Can't access cart storage. StackExchange.Redis.RedisConnectionException: The message timed out in the backlog attempting to send because no connection became available (5000ms) - Last Connection Exception: It was not possible to connect to the redis server(s). ConnectTimeout, command=HMGET, timeout: 5000, inst: 0, qu: 3, qs: 0, aw: False, bw: CheckingForTimeout, rs: NotStarted, ws: Initializing, in: 0, last-in: 0, cur-in: 0, sync-ops: 2, async-ops: 1253, serverEndpoint: redis-cart:6379, conn-sec: n/a, aoc: 0, mc: 1/1/0, mgr: 10 of 10 available, clientName: cartservice-5f86c68b6b-7957x
 ---> StackExchange.Redis.RedisConnectionException: It was not possible to connect to the redis server(s). ConnectTimeout
   at Microsoft.Extensions.Caching.StackExchangeRedis.RedisCache.GetAndRefreshAsync
   at cartservice.cartstore.RedisCartStore.GetCartAsync(String userId) in /app/cartstore/RedisCartStore.cs:line 90
could not retrieve cart
main.(*frontendServer).productHandler
"""

logs_simulados = [Document(page_content=log_real)]

#------

# Created the Vector Database
vector_db = Chroma.from_documents(documents=logs_simulados, embedding=embeddings)
retriever = vector_db.as_retriever(search_kwargs={"k": 2})

# Give instructions to the AI
system_prompt = (
    "You are a SRE engineer diagnosing problems. "
    "Use ONLY the following retrieved log fragments to answer the question. "
    "If you don't know the answer, say you don't know, don't invent anything.\n\n"
    "Retrieved Context (Logs):\n{context}"
)

prompt = ChatPromptTemplate.from_messages([
    ("system", system_prompt),
    ("human", "{question}"),
])

# Auxiliary function for formatting extracted logs
def format_docs(docs):
    return "\n\n".join(doc.page_content for doc in docs)

# LCEL (LangChain Expression Language) 
rag_chain = (
    {"context": retriever | format_docs, "question": RunnablePassthrough()}
    | prompt
    | llm
    | StrOutputParser()
)

# pregunta_usuario = "Why did the frontend fail to display the shopping cart?"
# print(f"\nAnalyst's Question: {pregunta_usuario}")
# print("Searching in vector database and consulting Qwen...\n")

# respuesta = rag_chain.invoke(pregunta_usuario)
# print(f"Naive RAG Diagnosis:\n{respuesta}")


# -----

pregunta_usuario = "I am an SRE. Analyze this log. What is the root cause of the 500 error in the frontend and what exact infrastructure command in Kubernetes should I run to fix the general cluster issue?"
print(f"\nAnalyst's Question: {pregunta_usuario}")
print("Consulting Qwen with real logs...\n")

respuesta = rag_chain.invoke(pregunta_usuario)
print(f"Naive RAG Diagnosis:\n{respuesta}")

# -----