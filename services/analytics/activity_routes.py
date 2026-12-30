from fastapi import APIRouter, Depends, HTTPException, Query

from database import save_activity, get_activities
from security import require_admin

router = APIRouter(tags=["HTTP Activity"])


# Sent by the Gateway, which does not forward this POST for clients.
@router.post("/activity", status_code=201)
def receive_activity(activity: dict):
    try:
        inserted = save_activity(activity)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "received": True,
        "inserted": inserted,
        "activityId": activity["activityId"],
    }


@router.get("/activity", dependencies=[Depends(require_admin)])
def list_activities(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    activities = get_activities(limit=limit, offset=offset)

    return {
        "count": len(activities),
        "activities": activities,
    }
