import json
import uuid
import re 

from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage
from k8s_tools import kubernetes_tools

print("1. Initializing the Naive SRE Agent (Baseline) with pure LangGraph...")

# 1. Initialize the local LLM
llm = ChatOllama(model="qwen2.5-coder", temperature=0)
llm_with_tools = llm.bind_tools(kubernetes_tools)

# 2. Define the State of the Graph
class State(TypedDict):
    messages: Annotated[list, add_messages]

# 3. Define the Nodes of our Graph
# def chatbot(state: State):
#     """The brain of the agent: analyzes the state and decides the next move."""
#     response = llm_with_tools.invoke(state["messages"])
    
#     # --- SRE RESILIENCE INTERCEPTOR ---
#     # If Qwen outputs raw JSON text instead of a native API tool call, we catch it and fix it!
#     if not response.tool_calls and response.content and "get_cluster_status" in response.content:
#         try:
#             # We look for the JSON block inside the text
#             text_content = response.content.strip()
#             if text_content.startswith("{") and text_content.endswith("}"):
#                 parsed = json.loads(text_content)
#                 if "name" in parsed:
#                     # Manually inject the tool call so LangGraph routing works
#                     response.tool_calls = [{
#                         "name": parsed["name"],
#                         "args": parsed.get("arguments", {}),
#                         "id": f"call_{uuid.uuid4().hex[:8]}"
#                     }]
#                     response.content = "" # Clear the text so it doesn't print prematurely
#         except json.JSONDecodeError:
#             pass
#     # ----------------------------------
            
#     return {"messages": [response]}


def chatbot(state: State):
    """The brain of the agent: analyzes the state and decides the next move."""
    response = llm_with_tools.invoke(state["messages"])
    
    # --- SRE RESILIENCE INTERCEPTOR V2 ---
    if not response.tool_calls and response.content:
        content = response.content.strip()
        parsed = None
        
        # 1. Check for XML format <tool_response>
        if "<tool_response>" in content:
            try:
                json_str = re.search(r"<tool_response>(.*?)</tool_response>", content, re.DOTALL).group(1)
                parsed = json.loads(json_str)
            except Exception:
                pass
        # 2. Check for raw JSON format
        elif content.startswith("{") and content.endswith("}"):
            try:
                parsed = json.loads(content)
            except Exception:
                pass
                
        # If we successfully intercepted a tool call, inject it!
        if parsed and "name" in parsed:
            response.tool_calls = [{
                "name": parsed["name"],
                "args": parsed.get("arguments", {}),
                "id": f"call_{uuid.uuid4().hex[:8]}"
            }]
            response.content = "" # Clear the text so the loop continues
    # ----------------------------------
            
    return {"messages": [response]}

# 4. Build the Graph Architecture
graph_builder = StateGraph(State)
graph_builder.add_node("chatbot", chatbot)
tool_node = ToolNode(tools=kubernetes_tools)
graph_builder.add_node("tools", tool_node)

# 5. Routing Logic
graph_builder.add_conditional_edges("chatbot", tools_condition)
graph_builder.add_edge("tools", "chatbot")
graph_builder.add_edge(START, "chatbot")

agent = graph_builder.compile()

if __name__ == "__main__":
    print("2. Agent is compiled. Simulating an incoming SRE alert...")
    
    system_prompt = """You are a Senior Site Reliability Engineer (SRE).
Your objective is to find the root cause of the reported Kubernetes issue.
CRITICAL INSTRUCTIONS:
1. You MUST use the 'get_cluster_status' tool first to identify failing pods.
2. If a pod is missing or in Error/CrashLoopBackOff, use 'get_pod_logs' with the exact pod name.
3. Explain step-by-step why the system failed based on the logs.
4. Provide the exact 'kubectl' command to fix the infrastructure.
IMPORTANT: Never output raw JSON. Always use the provided tool-calling functions natively."""

    user_query = "Users are reporting a 500 Internal Server Error when trying to add items to the cart in the web store. Investigate the cluster using your tools, find the root cause, and provide the exact kubectl command to fix it."
    
    print(f"\n[Incoming Alert]: {user_query}\n")
    print("3. Handing over control to the LangGraph Agent. Standby for autonomous diagnosis...\n")
    
    try:
        print("--- AGENT THOUGHT PROCESS ---\n")
        initial_state = {
            "messages": [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_query)
            ]
        }
        
        for event in agent.stream(initial_state, stream_mode="values"):
            message = event["messages"][-1]
            
            # 1. AI Message (Brain)
            if message.type == "ai":
                if hasattr(message, 'tool_calls') and message.tool_calls:
                    print(f"\n[ACTION] Agent decided to use tool: {message.tool_calls[0]['name']}")
                    print(f"[ACTION INPUT] {message.tool_calls[0]['args']}")
                elif message.content:
                    print("\n==================================================")
                    print("FINAL AGENT DIAGNOSIS (BASELINE)")
                    print("==================================================")
                    print(message.content)
            
            # 2. Tool Message (Hands)
            elif message.type == "tool":
                print(f"\n[OBSERVATION from {message.name}]:\n{message.content[:500]}... (truncated for readability)")
                
    except Exception as e:
        print(f"\n[ERROR] The agent encountered a critical failure: {e}")