"""Question Solver: solves an exam question, checks the answers in code and
plans the storyboard from the checked solution (instead of writer and director)."""
from app.agents.question_solver import build_storyboard, solve_question
from app.pipeline.events import publish
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class QuestionSolverNode(NodeType):
    type = "question_solver"
    label = "Question Solver"
    category = "Studio"
    scope = "studio"
    agent_label = "Solver"
    requires = ("topic",)
    produces = ("storyboard",)

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        project_id = state.get("project_id") or ctx.project_id
        solution = await solve_question(state["topic"], project_id=project_id)
        answers = "; ".join(f"{a.name} = {a.value:.4g} {a.unit}" for a in solution.answers)
        await publish(project_id, {
            "type": "workflow", "agent": self.agent_label, "node": "solve",
            "message": f"Solved and checked in code: {answers}.",
            "details": {"solution": solution.model_dump()},
        })
        storyboard = build_storyboard(solution)
        return {"storyboard": storyboard.model_dump(), "approved": True, "issues": []}
