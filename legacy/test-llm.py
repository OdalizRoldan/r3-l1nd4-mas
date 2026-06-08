from langchain_ollama import OllamaLLM

# 1. Instantiate the local model that was just downloaded
print("Starting connection with local Qwen 2.5 Coder...")
llm = OllamaLLM(model="qwen2.5-coder")

prompt = "Explain briefly what a CrashLoopBackOff error means in Kubernetes."

print(f"Question: {prompt}")
print("Waiting for AI response (this will use your CPU/GPU)...\n")

# 3. Execute
respuesta = llm.invoke(prompt)
print(f"Qwen's Response:\n{respuesta}")