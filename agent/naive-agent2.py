from langchain_ollama import ChatOllama
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate
from k8s_tools import kubernetes_tools

print("Initializing the Naive SRE Agent (Baseline)...")

# 1. Initialize the local LLM
llm = ChatOllama(model="qwen2.5-coder", temperature=0)

# 2. Define a strict System Prompt for the SRE Persona
system_prompt = """You are a Senior Site Reliability Engineer (SRE) investigating a Kubernetes cluster.
Your objective is to find the root cause of the reported issue.

CRITICAL INSTRUCTIONS:
1. You MUST use the 'get_cluster_status' tool first to identify failing pods.
2. If a pod is missing, in 'Error', or 'CrashLoopBackOff', use the 'get_pod_logs' tool.
3. In your final answer, you MUST be explicit: quote the exact error lines from the logs you found.
4. Explain step-by-step why the system failed based on those logs.
5. Provide the exact 'kubectl' command to fix the infrastructure.
"""

# 3. Create the prompt template required for Tool Calling Agents
prompt = ChatPromptTemplate.from_messages([
    ("system", system_prompt),
    ("human", "{input}"),
    ("placeholder", "{agent_scratchpad}"),
])

# 4. Construct the standard Tool Calling Agent (Highly stable, no deprecation warnings)
agent = create_tool_calling_agent(llm, kubernetes_tools, prompt)

# 5. Create the executor that manages the Thought-Action loop
agent_executor = AgentExecutor(
    agent=agent, 
    tools=kubernetes_tools, 
    verbose=True, # Shows the entire thought process in the terminal
    handle_parsing_errors=True,
    max_iterations=5
)

if __name__ == "__main__":
    print("2. Agent is ready. Simulating an incoming SRE alert...")
    
    # The Scenario: The exact same error we generated in the cluster
    user_query = "Users are reporting a 500 Internal Server Error when trying to add items to the cart in the web store. Investigate the cluster using your tools, find the root cause, and provide the exact kubectl command to fix it."
    
    print(f"\n[Incoming Alert]: {user_query}\n")
    print("3. Handing over control to the Naive Agent. Standby for autonomous diagnosis...\n")
    
    try:
        print("--- AGENT THOUGHT PROCESS ---")
        
        # Execute the agent
        response = agent_executor.invoke({"input": user_query})
        
        print("\n==================================================")
        print("FINAL AGENT DIAGNOSIS (BASELINE)")
        print("==================================================")
        print(response["output"])
        
    except Exception as e:
        print(f"\n[ERROR] The agent encountered a critical failure: {e}")