"""Producer: feasibility review with a revision loop."""
from app.agents.studio_graph import review_node
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class ProducerReviewNode(NodeType):
    type = "producer_review"
    label = "Producer Review"
    category = "Studio"
    scope = "studio"
    legacy_name = "review"
    agent_label = "Producer"
    requires = ("storyboard",)
    produces = ("approved", "issues", "revisions", "topic_requirements", "topic_coverage", "student_review")
    branches = ("approved", "revise")
    loop_limits = {"revise": "max_revisions"}
    params = (
        ParamSpec(name="max_revisions", type="int", default=2, label="Max revisions", min=0, max=5),
        ParamSpec(name="model", type="str", default=None, label="Model", settings_key="planner_model"),
        ParamSpec(name="system_prompt", type="text", default=None, label="System prompt", prompt_key="producer"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        update = await review_node(state)
        return {**update, "revisions": ctx.visit}

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        if merged.get("approved") or ctx.visit >= params["max_revisions"] + 1:
            return "approved"
        return "revise"
