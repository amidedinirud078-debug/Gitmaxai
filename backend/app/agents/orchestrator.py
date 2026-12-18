from dataclasses import dataclass
SUPPORTED_AGENTS = {"developer", "debugging", "security", "devops", "database", "testing", "research"}
@dataclass
class AgentPlan:
    agent: str
    task: str
    status: str = "planned"
def plan_agent(agent: str, task: str) -> AgentPlan:
    if agent not in SUPPORTED_AGENTS:
        raise ValueError("Unknown agent")
    if not task.strip() or len(task) > 8000:
        raise ValueError("Task must contain 1–8000 characters")
    return AgentPlan(agent=agent, task=task)
