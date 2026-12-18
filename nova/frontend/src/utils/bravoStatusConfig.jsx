/**
 * bravoStatusConfig.jsx — Configuración de estados y StatusBadge sobrio y legible
 */
import React from 'react'

export const STATUS_CONFIG_BRAVO = {
  pendiente:           { label: 'Por Aprobar',          dot: '#e0b45a', badge: 'bg-amber-500/12 border-amber-400/30 text-amber-300' },
  recibido:            { label: 'Recibido',             dot: '#60a5fa', badge: 'bg-sky-500/12 border-sky-400/25 text-sky-300' },
  diagnostico:         { label: 'En Diseño',            dot: '#c084fc', badge: 'bg-violet-500/12 border-violet-400/25 text-violet-300' },
  presupuesto_enviado: { label: 'Cotización Enviada',   dot: '#a78bfa', badge: 'bg-violet-500/12 border-violet-400/25 text-violet-200' },
  diseno_aprobado:     { label: 'Diseño Aprobado',      dot: '#34d399', badge: 'bg-emerald-500/12 border-emerald-400/25 text-emerald-300' },
  esperando_repuesto:  { label: 'Falta Insumo',         dot: '#fb923c', badge: 'bg-orange-500/12 border-orange-400/25 text-orange-300' },
  en_reparacion:       { label: 'En Producción',        dot: '#38bdf8', badge: 'bg-sky-500/14 border-sky-400/30 text-sky-200' },
  listo:               { label: 'Listo p/ Entrega',     dot: '#10b981', badge: 'bg-emerald-500/14 border-emerald-400/30 text-emerald-300' },
  entregado:           { label: 'Entregado',            dot: '#71717a', badge: 'bg-zinc-500/12 border-zinc-600/30 text-zinc-400' },
  cancelado:           { label: 'Cancelado',            dot: '#f43f5e', badge: 'bg-rose-500/12 border-rose-500/25 text-rose-300' },
  critico:             { label: 'Prioritario',          dot: '#f43f5e', badge: 'bg-rose-500/16 border-rose-400/35 text-rose-200' },
  en_garantia:         { label: 'En Garantía',          dot: '#f472b6', badge: 'bg-pink-500/12 border-pink-400/25 text-pink-300' },
}

export const STATUS_LABELS_BRAVO = {
  pendiente:           'Por Aprobar',
  recibido:            'Recibido',
  diagnostico:         'En Diseño',
  diseno_aprobado:     'Diseño Aprobado',
  esperando_repuesto:  'Falta Insumo',
  presupuesto_enviado: 'Cotización Enviada',
  en_reparacion:       'En Producción',
  listo:               'Listo p/ Entrega',
  entregado:           'Entregado',
  cancelado:           'Cancelado',
  critico:             'Prioritario',
}

export const STAGES_SEQUENCE = [
  'pendiente',
  'recibido',
  'diagnostico',
  'diseno_aprobado',
  'esperando_repuesto',
  'presupuesto_enviado',
  'en_reparacion',
  'listo',
  'entregado',
]

export function StatusBadge({ status }) {
  const cfg = STATUS_CONFIG_BRAVO[status] ?? STATUS_CONFIG_BRAVO.recibido
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-[11px] font-medium border ${cfg.badge}`}>
      <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: cfg.dot }} />
      {cfg.label}
    </span>
  )
}
