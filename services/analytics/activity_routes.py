from fastapi import APIRouter, HTTPException, Query

from database import save_activity, get_activities

router = APIRouter(tags=["HTTP Activity"])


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


@router.get("/activity")
def list_activities(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    activities = get_activities(limit=limit, offset=offset)

    return {
        "count": len(activities),
        "activities": activities,
    }