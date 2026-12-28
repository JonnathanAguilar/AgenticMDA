"""Carpeta de cada proyecto generado (C7): codigo, docker-compose y LEEME, listos para usar.

Cada ejecucion que llega a un codigo aprobado deja su proyecto en `<proyectos_dir>/<slug>`.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from config.logging_config import get_logger

logger = get_logger(__name__)


def slug(texto: str, limite: int = 48) -> str:
    """`Facturación para tienda de abarrotes` -> `facturacion-para-tienda-de-abarrotes`."""
    llano = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    partes = re.sub(r"[^a-z0-9]+", "-", llano.lower()).strip("-")
    if len(partes) > limite:
        partes = partes[:limite].rsplit("-", 1)[0]
    return partes or "proyecto"


def nombre_de_carpeta(state: dict[str, Any]) -> str:
    """El dominio del negocio segun el CIM y el final del identificador de la ejecucion."""
    cim = state.get("cim") or {}
    run_id = str(state.get("run_id") or "")
    sufijo = run_id.rsplit("-", 1)[-1][:8] if run_id else "local"
    return f"{slug(str(cim.get('dominio') or 'proyecto'))}-{sufijo}"


def _leeme(state: dict[str, Any], carpeta: str) -> str:
    cim = state.get("cim") or {}
    psm = state.get("psm") or {}
    from services.vista_psm import permisos_del_psm

    permisos = permisos_del_psm(psm, cim, state.get("pim") or {})
    usuarios = (
        "\n".join(f"| `{r.identificador}` | `{r.identificador}` | {r.nombre} |" for r in permisos.roles)
        if permisos
        else ""
    )
    administrador = next((r.nombre for r in permisos.roles if r.identificador == permisos.administrador), "") if permisos else ""
    acceso = (
        "## Usuarios de prueba\n\n"
        "Uno por rol, con usuario y clave iguales (solo para probar; desactívalos con "
        "`USUARIOS_DE_PRUEBA=false`):\n\n| Usuario | Clave | Rol |\n|---|---|---|\n" + usuarios + "\n\n"
        "## Uso real\n\n"
        "Con `USUARIOS_DE_PRUEBA=false` y la base sin cuentas, la primera visita crea la cuenta del "
        f"administrador ({administrador}) con la clave que elijas. Desde «Cuentas» da de alta a las demás "
        "personas con su rol y desactiva o restablece sus claves; cada uno cambia la suya en «Mi clave». "
        "Las claves se guardan cifradas (ADR-054).\n"
        if usuarios
        else "El sistema no pide sesión: el negocio no declaró roles.\n"
    )
    return f"""# {(cim.get('dominio') or 'Proyecto generado').strip().capitalize()}

Generado por Agentic MDA a partir de requisitos en lenguaje natural (ejecución `{state.get('run_id', '')}`).
Pila: {psm.get('pila', 'fastapi_postgresql')} · arquitectura {psm.get('estilo_arquitectonico', 'por_capas')}.

## Cómo levantarlo

Requiere Docker. Desde esta carpeta:

```bash
docker compose up --build
```

- Aplicación: http://127.0.0.1:8080
- API (documentación interactiva): http://127.0.0.1:8000/docs

Los puertos se cambian con las variables `PUERTO_WEB` y `PUERTO_API`. El esquema de la base
(`sql/schema.sql`) se aplica la primera vez que se crea su volumen; para empezar de cero:
`docker compose down -v`.

{acceso}
## Estructura

- `app/`: el servicio FastAPI (modelos, esquemas, rutas y operaciones).
- `sql/schema.sql`: el esquema de PostgreSQL, con las reglas de negocio como restricciones.
- `frontend/`: la aplicación web y su `modelo.json`.
- `docker-compose.yml`, `Dockerfile`, `Dockerfile.web`, `nginx.conf`: el despliegue.
- `modelos/`: los modelos CIM, PIM y PSM de los que salió el código, en XMI sobre sus
  metamodelos Ecore (se abren en Eclipse EMF), y los diagramas UML del PIM y del PSM (`.mmd`).

Carpeta: `{carpeta}`.
"""


def guardar_proyecto(state: dict[str, Any], archivos: list[dict[str, str]]) -> Path | None:
    """Escribe el proyecto en su carpeta; None si la copia esta desactivada."""
    from config.settings import get_settings
    from services.m2t_service import escribir_en_disco, render_docker

    raiz = get_settings().proyectos_dir
    if not raiz or not archivos:
        return None
    carpeta = nombre_de_carpeta(state)
    psm = state.get("psm") or {}
    docker = render_docker(
        psm.get("pila", "fastapi_postgresql"), carpeta, clave_etiqueta="mda.proyecto", autonomo=True,
        usuarios_de_prueba=False,  # proyecto para usar: sin cuentas de prueba (reunion 03)
    )
    from services.mda.salidas import archivos_de_modelos

    # M4b: los modelos de la ejecucion en XMI, sus metamodelos y sus diagramas UML.
    modelos = archivos_de_modelos(state, con_metamodelos=True)
    completos = (
        list(archivos)
        + [{"ruta": r, "contenido": c} for r, c in docker.items()]
        + [{"ruta": f"modelos/{n}", "contenido": c} for n, c in modelos.items()]
        + [{"ruta": "LEEME.md", "contenido": _leeme(state, carpeta)}]
    )
    return escribir_en_disco(completos, carpeta, raiz)
