import os
from django.http import FileResponse, Http404, HttpResponse
from django.conf import settings
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny

UPDATES_DIR = settings.BASE_DIR / 'updates'


@api_view(['GET'])
@permission_classes([AllowAny])
def serve_update_file(request, filename):
    """Serve update files for Electron auto-updater."""
    file_path = UPDATES_DIR / filename

    if not file_path.exists():
        raise Http404(f"Update file '{filename}' not found")

    # For YAML files, return as text
    if filename.endswith('.yml'):
        with open(file_path, 'r') as f:
            content = f.read()
        return HttpResponse(content, content_type='text/yaml')

    # For exe and blockmap files, serve as binary
    response = FileResponse(
        open(file_path, 'rb'),
        content_type='application/octet-stream'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Content-Length'] = os.path.getsize(file_path)
    return response
