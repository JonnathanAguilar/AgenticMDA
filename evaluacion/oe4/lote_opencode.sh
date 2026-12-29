#!/usr/bin/env bash
# Linea base OpenCode + deepseek-flash: 3 corridas por caso en carpetas aisladas y su medicion.
# Uso: bash evaluacion/oe4/lote_opencode.sh
set -u
cd "$(dirname "$0")/../../mda_pipeline"
export PYTHONPATH=".;../evaluacion/oe4"
PY=venv/Scripts/python.exe
LOG=../evaluacion/oe4/opencode-oficiales.log
MED=../evaluacion/oe4/medir-oficiales-opencode.log
TOPE_USD=${TOPE_USD:-0.90}
for caso in tienda_rural ferreteria; do
  for n in 1 2 3; do
    R="../evaluacion/oe4/resultados/$caso/opencode-$n"
    if [ ! -f "$R/corrida.json" ]; then
      echo "=== $caso $n $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$LOG"
      "$PY" ../evaluacion/oe4/opencode_directo.py "$caso" "$n" >> "$LOG" 2>&1
      estado=$?
      if [ $estado -ne 0 ]; then echo "=== DETENIDO: $caso $n terminó con código $estado" >> "$LOG"; exit $estado; fi
    fi
    if [ ! -f "$R/medicion.json" ]; then
      echo "=== $caso opencode-$n $(date -u +%H:%M:%S)" >> "$MED"
      "$PY" ../evaluacion/oe4/medir.py "$caso" --directo "$R" >> "$MED" 2>&1
    fi
    gasto=$("$PY" - <<'EOF'
import glob, json
from datetime import datetime
from benchmarks.modelos import costo_o_nada
total = 0.0
for f in glob.glob("../evaluacion/oe4/resultados/*/opencode-[123]/corrida.json"):
    c = json.load(open(f, encoding="utf-8"))
    u = c["uso_total"]
    t = {"input": u["input_tokens"], "cache_read": u["cached_input_tokens"], "output": u["output_tokens"]}
    total += costo_o_nada(c["modelo"], t, momento=datetime.fromisoformat(c["inicio_utc"])) or 0.0
print(f"{total:.3f}")
EOF
)
    echo "=== gasto acumulado de las corridas: $gasto USD" >> "$LOG"
    if "$PY" -c "import sys; sys.exit(0 if float('$gasto') > float('$TOPE_USD') else 1)"; then
      echo "=== DETENIDO: gasto $gasto USD supera el tope $TOPE_USD" >> "$LOG"; exit 4
    fi
  done
done
echo "=== FIN $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$LOG"
