import subprocess
from langchain_core.tools import tool

@tool
def get_cluster_status(query: str = "") -> str:
    """
    Useful for viewing the overall status of the Kubernetes cluster.
    Executes 'kubectl get pods' and returns the list of microservices and their current status (Running, Error, CrashLoopBackOff).
    """
    try:
        # Execute the actual command in the terminal
        result = subprocess.run(
            ["kubectl", "get", "pods"], 
            capture_output=True, text=True, check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        return f"Error executing kubectl get pods: {e.stderr}"

@tool
def get_pod_logs(pod_name: str) -> str:
    """
    Useful for fetching the logs of a specific Kubernetes pod.
    You must provide the EXACT pod name (e.g., 'cartservice-5f86c68b6b-7957x').
    Returns the last 50 lines of the log.
    """
    try:
        result = subprocess.run(
            ["kubectl", "logs", pod_name, "--tail=50"], 
            capture_output=True, text=True, check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        return f"Error fetching logs for pod {pod_name}. Make sure the name is correct. Details: {e.stderr}"

@tool
def get_services(query: str = "") -> str:
    """
    Useful for viewing network services (Services/LoadBalancers) in Kubernetes and their IPs/Ports.
    Executes 'kubectl get svc'.
    """
    try:
        result = subprocess.run(
            ["kubectl", "get", "svc"], 
            capture_output=True, text=True, check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        return f"Error executing kubectl get svc: {e.stderr}"

# Package the tools into a list to provide them to the Agent later
kubernetes_tools = [get_cluster_status, get_pod_logs, get_services]

# --- LOCAL TESTING BLOCK ---
if __name__ == "__main__":
    print("Starting Kubernetes tools test...")
    print("\n1. Testing get_cluster_status():")
    print(get_cluster_status.invoke(""))

    print("\n2. Testing get_pod_logs:")
    print(get_pod_logs.invoke("cartservice-5f86c68b6b-7957x"))

    print("\n3. Testing get_services:")
    print(get_services.invoke(""))