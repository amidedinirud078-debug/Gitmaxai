from app.agents.orchestrator import plan_agent
def test_known_agent_can_be_planned_without_execution():
    plan = plan_agent("security", "Review authentication boundary")
    assert plan.status == "planned"
def test_unknown_agent_is_rejected():
    try:
        plan_agent("root-shell", "execute")
    except ValueError:
        return
    assert False
