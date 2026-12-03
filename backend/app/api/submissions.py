# Authenticated submission and EXP awards.
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from app.api.auth import UserInfo
from app.api.roles import require_student
from app.db.connection import DatabaseNotConfigured, get_engine
from point_calculator import SubmissionType, calculate_submission_points
from app.core.levels import EXP_PER_LEVEL
router = APIRouter(prefix="/submissions", tags=["submissions"])
class AssignmentSubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canvas_course_id: int = Field(gt=0, le=9223372036854775807)
    canvas_assignment_id: int = Field(gt=0, le=9223372036854775807)
    submission_type: SubmissionType = "assignment"
    canvas_resource_type: Literal["assignment", "quiz"] = "assignment"
    assignment_title: str = Field(min_length=1, max_length=255)
    course_name: str | None = Field(default=None, max_length=150)
    due_at: datetime
    submitted_at: datetime

class AssignmentSubmissionResponse(BaseModel):
    submission_id: int
    points_awarded: int
    total_points: int
    current_level: int

@router.post("/record", response_model=AssignmentSubmissionResponse, status_code=status.HTTP_201_CREATED)
@router.post("/assignment", response_model=AssignmentSubmissionResponse, status_code=status.HTTP_201_CREATED)
def award_assignment(
    body: AssignmentSubmissionRequest,
# only students earn EXP, admins get a 403
    user: UserInfo = Depends(require_student)) -> AssignmentSubmissionResponse:
    if body.canvas_resource_type == "quiz" and body.submission_type == "assignment":
        raise HTTPException(status_code=422, detail="A Canvas quiz cannot be recorded as an assignment")
    try:
        points = calculate_submission_points(body.submission_type, body.due_at, body.submitted_at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
# Quiz IDs and assignment IDs use separate namespaces in the existing signed BIGINT column.
# Negative IDs identify native Canvas quiz URLs; existing assignment records remain unchanged.
    resource_id = -body.canvas_assignment_id if body.canvas_resource_type == "quiz" else body.canvas_assignment_id
# Store all database DATETIME values in UTC.
    due_utc = body.due_at.astimezone(timezone.utc).replace(tzinfo=None)
    submitted_utc = body.submitted_at.astimezone(timezone.utc).replace(tzinfo=None)
    try:
# All database writes succeed or fail together.
        with get_engine().begin() as connection:
            result = connection.execute(
                text("""
                    INSERT INTO submissions (user_id,assignment_title,course_name,
                        submission_type,due_at,submitted_at,canvas_course_id,canvas_assignment_id)
                    VALUES (:user_id,:assignment_title,:course_name,:submission_type,:due_at,:submitted_at,
                        :canvas_course_id,:canvas_assignment_id)
                """),
                {
                    "user_id": user.user_id,
                    "assignment_title": body.assignment_title,
                    "course_name": body.course_name,
                    "submission_type": body.submission_type,
                    "due_at": due_utc,
                    "submitted_at": submitted_utc,
                    "canvas_course_id": body.canvas_course_id,
                    "canvas_assignment_id": resource_id,
                })
            submission_id = int(result.lastrowid)
            connection.execute(
                text("""
                    INSERT INTO point_transactions (
                        submission_id,
                        points_awarded,
                        reason
                    )
                    VALUES (
                        :submission_id,
                        :points,
                        :reason
                    )
                """),
                {
                    "submission_id": submission_id,
                    "points": points,
                    "reason": "Assignment submission timing" if body.submission_type == "assignment"
                        else f"Fixed {body.submission_type} EXP",
                })
            connection.execute(
                text("""
                    INSERT INTO user_progress (
                        user_id,
                        total_points
                    )
                    VALUES (
                        :user_id,
                        :points
                    )
                    ON DUPLICATE KEY UPDATE
                        total_points = total_points + :points
                """),
                {
                    "user_id": user.user_id,
                    "points": points,
                })
# Recalculate the level after adding EXP ,runs inside the existing database transaction
            connection.execute(
                text("""
                    UPDATE user_progress
                    SET current_level =
                        FLOOR(total_points / :exp_per_level) + 1
                    WHERE user_id = :user_id
                """),
                {
                    "exp_per_level": EXP_PER_LEVEL,
                    "user_id": user.user_id,
                })
            progress = connection.execute(
                text("""
                    SELECT total_points, current_level
                    FROM user_progress
                    WHERE user_id = :user_id
                """),
                {"user_id": user.user_id}).mappings().one()
            total_points = int(progress["total_points"])
            current_level = int(progress["current_level"])
    except IntegrityError as exc:
# MySQL error 1062: duplicate unique key.
        if getattr(exc.orig, "args", ())[:1] == (1062,):
            raise HTTPException(status_code=409, detail="Points already recorded for this assignment") from exc
        raise HTTPException(status_code=503, detail="Database write failed") from exc
    except (DatabaseNotConfigured, SQLAlchemyError) as exc:
        raise HTTPException(status_code=503, detail="Database is not available") from exc
    return AssignmentSubmissionResponse(submission_id=submission_id, points_awarded=points, total_points=total_points,
        current_level=current_level)
