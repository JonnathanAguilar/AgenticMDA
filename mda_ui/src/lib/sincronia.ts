/** La vista solo muestra el estado cuando han llegado la bitácora y el estado global. */

import type { Conexion } from "./useRunStream";

export interface Sincronia {
  /** Estado del resumen REST; `undefined` mientras no ha llegado. */
  estadoResumen: string | undefined;
  /** Si el resumen dice que la ejecución terminó. */
  resumenTerminal: boolean;
  /** Si el stream ya entregó el evento terminal. */
  terminalRecibido: boolean;
  eventosRecibidos: number;
  conexion: Conexion;
}

export function estaSincronizada(s: Sincronia): boolean {
  if (s.estadoResumen === undefined) return false;
  // El servidor cierra el stream al terminar de entregar: no hay más que esperar.
  if (s.conexion === "cerrada") return true;
  // Terminada: su estado final está en el último evento; hasta entonces, la repetición
  // de la bitácora pasa por estados intermedios que no corresponden a nada.
  if (s.resumenTerminal) return s.terminalRecibido;
  // En vivo: el primer evento (`ejecucion_iniciada`) basta; lo demás llega en vivo.
  return s.eventosRecibidos > 0;
}
