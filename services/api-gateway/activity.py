import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone

import httpx
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)


def identify_client(user_agent: str):
    """Basic browser, operating system and device identification."""

    ua = (user_agent or "").lower()

    if "edg/" in ua:
        browser = "Edge"
    elif "chrome/" in ua and "chromium" not in ua:
        browser = "Chrome"
    elif "firefox/" in ua:
        browser = "Firefox"
    elif "safari/" in ua and "chrome/" not in ua:
        browser = "Safari"
    else:
        browser = "Unknown"

    if "windows" in ua:
        operating_system = "Windows"
    elif "android" in ua:
        operating_system = "Android"
    elif "iphone" in ua or "ipad" in ua or "ios" in ua:
        operating_system = "iOS"
    elif "mac os" in ua or "macintosh" in ua:
        operating_system = "macOS"
    elif "linux" in ua:
        operating_system = "Linux"
    else:
        operating_system = "Unknown"

    if "ipad" in ua or "tablet" in ua:
        device_type = "Tablet"
    elif "mobile" in ua or "iphone" in ua or "android" in ua:
        device_type = "Mobile"
    else:
        device_type = "Desktop"

    return browser, operating_system, device_type


class ActivityMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request, call_next):
        # Docker and Kubernetes call /health every few seconds: not a client activity.
        if request.url.path == "/health":
            return await call_next(request)

        start = time.perf_counter()
        status_code = 500

        try:
            response = await call_next(request)
            status_code = response.status_code
            return response

        finally:
            duration_ms = round(
                (time.perf_counter() - start) * 1000, 2
            )

            user_agent = request.headers.get("user-agent", "")
            browser, operating_system, device_type = identify_client(
                user_agent
            )

            forwarded_for = request.headers.get("x-forwarded-for")
            client_ip = (
                forwarded_for.split(",")[0].strip()
                if forwarded_for
                else (
                    request.client.host
                    if request.client
                    else None
                )
            )

            activity = {
                "activityId": str(uuid.uuid4()),
                "method": request.method,
                "path": request.url.path,
                "statusCode": status_code,
                "durationMs": duration_ms,
                "clientIp": client_ip,
                "userAgent": user_agent,
                "browser": browser,
                "operatingSystem": operating_system,
                "deviceType": device_type,
                "occurredAt": datetime.now(timezone.utc).isoformat(),
            }

            # Send asynchronously: analytics failure must not affect
            # the original client response.
            task = asyncio.create_task(
                self._send_activity(request, activity)
            )

            tasks = getattr(request.app.state, "activity_tasks", None)
            if tasks is not None:
                tasks.add(task)
                task.add_done_callback(tasks.discard)

    async def _send_activity(self, request, activity):
        # The Registry first (Lab 5 Problem 2), then ANALYTICS_SERVICE_URL.
        analytics_url = request.app.state.registry.resolve(
            "analytics-service"
        ) or request.app.state.services.get("analytics-service")

        if not analytics_url:
            logger.debug("analytics-service is not registered")
            return

        url = analytics_url.rstrip("/") + "/activity"

        try:
            await request.app.state.http.post(
                url,
                json=activity,
                timeout=2.0,
            )
        except (httpx.HTTPError, asyncio.TimeoutError) as exc:
            logger.warning("Could not send activity to Analytics: %s", exc)
        except Exception:
            logger.exception("Unexpected error while sending activity")
