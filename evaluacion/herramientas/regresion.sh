#!/usr/bin/env bash
# Lote de regresion: una corrida por caso del corpus, con Docker y sin ARQ ni PATRONES.
# Uso: bash evaluacion/herramientas/regresion.sh <lote>
set -u
FASE="${1:?fase, p. ej. C2}"
CORRIDAS="${CORRIDAS:-c1}"
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$RAIZ/mda_pipeline/venv/Scripts/python.exe"
[ -x "$PY" ] || PY="$RAIZ/mda_pipeline/venv/bin/python"
export OMITIR_ARQ=true OMITIR_PATRONES=true PYTHONIOENCODING=utf-8

# Pares carpeta:caso; CASOS_REGRESION elige un subconjunto.
# SEMILLA_FASE arranca cada caso en el PSM con el CIM y el PIM de otro lote.
CASOS_REGRESION="${CASOS_REGRESION:-simple:simple_tienda_barrio tienda_mascotas:tienda_mascotas medio:facturacion_tienda kardex_llantas:kardex_llantas complejo:inventario_proveedores farmacia:farmacia}"

cd "$RAIZ/mda_pipeline" || exit 1
for par in $CASOS_REGRESION; do
  etiqueta="${par%%:*}"
  dir="$RAIZ/mda_pipeline/corpus/casos/${par#*:}"
  aclaraciones=()
  [ -f "$dir/aclaraciones.json" ] && aclaraciones=(--aclaraciones "$dir/aclaraciones.json")
  for corrida in $CORRIDAS; do
    semilla=()
    [ -n "${SEMILLA_FASE:-}" ] && semilla=(--semilla "$RAIZ/evaluacion/regresion/$SEMILLA_FASE/$etiqueta/$corrida")
    echo "=== $FASE $etiqueta $corrida $(date +%H:%M:%S)"
    "$PY" "$RAIZ/evaluacion/herramientas/run_e2e.py" "$etiqueta" "$corrida" "$dir/texto.md" \
      --aceptacion "$dir/aceptacion.json" "${aclaraciones[@]}" "${semilla[@]}" --raiz "regresion/$FASE" \
      > "$RAIZ/evaluacion/regresion/$FASE.$etiqueta.$corrida.out" 2>&1
    echo "    salida $?"
  done
done
echo "=== fin $(date +%H:%M:%S)"
