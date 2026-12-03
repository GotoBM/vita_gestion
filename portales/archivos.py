import mimetypes

from django.http import FileResponse, Http404


def servir(campo, nombre, request, previsualizable):
    """Entrega un archivo privado ya autorizado por la vista que llama."""
    try:
        contenido = campo.open('rb')
    except FileNotFoundError:
        raise Http404('El archivo ya no está disponible.')
    descargar = request.GET.get('descargar') == '1' or not previsualizable
    tipo, _ = mimetypes.guess_type(nombre)
    respuesta = FileResponse(contenido, as_attachment=descargar, filename=nombre,
                             content_type=tipo or 'application/octet-stream')
    respuesta['Cache-Control'] = 'private, no-store'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta
