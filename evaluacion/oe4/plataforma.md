## Requisitos de plataforma

Son los mismos que el pipeline Agentic MDA fija por configuración. No son requisitos del negocio.

- **Backend:** API REST en Python con FastAPI y SQLAlchemy, sobre PostgreSQL 16.
- **Alcance:** solo el backend; la interfaz gráfica no se evalúa.
- **Despliegue:** un `docker-compose.yml` en la raíz con dos servicios:
  - `db`: imagen `postgres:16`, usuario `postgres`, clave `postgres`, base `app`, con `healthcheck`.
  - `app`: se construye con el `Dockerfile` de la raíz, depende de `db` (condición `service_healthy`), recibe `DATABASE_URL=postgresql+psycopg://postgres:postgres@db:5432/app` y publica `"127.0.0.1:${PUERTO_API:-8000}:8000"`.
- **Arranque:**
  - La aplicación escucha en el puerto 8000.
  - Crea sus tablas al arrancar.
  - Empieza con la base vacía: sin datos de ejemplo ni cuentas de prueba.
- **OpenAPI:** se publica en `/openapi.json` (el de FastAPI por defecto) y documenta los cuerpos de cada operación.
- **Inicio de sesión:** si el sistema lo exige, cuando no existe ninguna cuenta debe permitir crear la primera desde la propia API. Las demás peticiones usan `Authorization: Bearer <token>`.
- **Reglas de negocio:** cuando una regla del negocio impide una operación, se responde con un código 4xx y un mensaje claro, nunca con un 500.
- **Dependencias:** van en `requirements.txt`, con versiones fijas.
