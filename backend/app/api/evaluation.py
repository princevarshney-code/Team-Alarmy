from fastapi import APIRouter, Depends

from app.auth.dependencies import require_role
from app.auth.schemas import Role
from app.evaluation import evaluate_scenarios
from app.schemas.operations import EvaluationResponse

router = APIRouter(
    prefix="/api/evaluation",
    tags=["evaluation"],
    dependencies=[
        Depends(
            require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST, Role.VIEWER)
        )
    ],
)


@router.get("/scenarios", response_model=EvaluationResponse)
def get_scenario_evaluation() -> EvaluationResponse:
    return evaluate_scenarios()
