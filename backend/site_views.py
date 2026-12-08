from django.conf import settings
from django.http import FileResponse, JsonResponse


def index(request):
    try:
        entry_point = (settings.FRONTEND_DIST / "index.html").open("rb")
    except FileNotFoundError:
        return JsonResponse({"error": {"code": "frontend_unavailable", "message": "Build the frontend first."}}, status=503)
    return FileResponse(entry_point, content_type="text/html", headers={"Cache-Control": "no-cache"})


def health(request):
    ready = (settings.FRONTEND_DIST / "index.html").is_file()
    return JsonResponse({"status": "ok" if ready else "frontend_unavailable"}, status=200 if ready else 503)
