"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { PATRON_NOMBRE, sugerirNombre } from "@/lib/corpus";

export function NuevoCaso({ onCreado }: { onCreado: (nombre: string) => void }) {
  const cliente = useQueryClient();
  const [titulo, setTitulo] = useState("");
  const [nombre, setNombre] = useState("");
  const [nombreTocado, setNombreTocado] = useState(false);
  const [descripcion, setDescripcion] = useState("");
  const [requisitos, setRequisitos] = useState("");

  const clave = nombreTocado ? nombre : sugerirNombre(titulo);
  const claveValida = PATRON_NOMBRE.test(clave);

  const crear = useMutation({
    mutationFn: api.crearCaso,
    onSuccess: (caso) => {
      cliente.invalidateQueries({ queryKey: ["corpus"] });
      onCreado(caso.nombre);
    },
  });

  const enviar = (e: React.FormEvent) => {
    e.preventDefault();
    crear.mutate({ nombre: clave, titulo, descripcion, requisitos, nota: "" });
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Nuevo caso</CardTitle>
        <CardDescription>
          Se guarda como versión 1. La clave no se puede cambiar después: la usan los scripts y la
          metadata de las ejecuciones.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={enviar} className="flex flex-col gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="nuevo-titulo">Título</Label>
              <Input
                id="nuevo-titulo"
                value={titulo}
                onChange={(e) => setTitulo(e.target.value)}
                placeholder="Gimnasio de barrio"
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="nuevo-nombre">Clave</Label>
              <Input
                id="nuevo-nombre"
                value={clave}
                onChange={(e) => {
                  setNombreTocado(true);
                  setNombre(e.target.value);
                }}
                className="font-mono"
                aria-invalid={clave !== "" && !claveValida}
              />
              {clave !== "" && !claveValida && (
                <p className="text-xs text-destructive">
                  De 3 a 64 caracteres: minúsculas, dígitos y guion bajo.
                </p>
              )}
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="nuevo-descripcion">Descripción</Label>
            <Input
              id="nuevo-descripcion"
              value={descripcion}
              onChange={(e) => setDescripcion(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="nuevo-requisitos">Requisitos</Label>
            <Textarea
              id="nuevo-requisitos"
              value={requisitos}
              onChange={(e) => setRequisitos(e.target.value)}
              placeholder="Describe el negocio con las palabras de su dueño…"
              className="min-h-64"
            />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="submit"
              disabled={!titulo.trim() || !claveValida || !requisitos.trim() || crear.isPending}
            >
              {crear.isPending ? "Creando…" : "Crear caso"}
            </Button>
            {crear.error && <p className="text-sm text-destructive">{crear.error.message}</p>}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
