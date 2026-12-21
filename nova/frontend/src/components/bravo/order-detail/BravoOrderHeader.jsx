import { motion } from 'framer-motion'
import {
  ArrowLeft, Download, Wrench, Printer, Edit2, Save, X, Ban, AlertTriangle, Flame,
} from 'lucide-react'
import WhatsAppButton from '../../WhatsAppButton'
import { StatusBadge } from '../../../utils/bravoStatusConfig'
import { generateBravoClientPDF, generateBravoProductionPDF } from '../../../utils/generateBravoPDF'
import { generateBravoOrderPDF } from '../../../utils/generateBravoOrderPDF'
import { printRepairSticker } from './printRepairSticker'

function sanitizeClpInput(raw) {
  return String(raw || '').replace(/[^\d]/g, '')
}

export default function BravoOrderHeader({
  repair,
  client,
  hasCatalogItems,
  isAdmin,
  isEditing,
  saving,
  cancelling,
  downloadingFile,
  inputCost,
  setInputCost,
  sendingQuote,
  onBack,
  onSendQuote,
  onApproveManual,
  onRejectRequest,
  onDownloadAllAssets,
  onStartEdit,
  onCancelEdit,
  onSave,
  onCancelOrder,
}) {
  const showPendingBanner = ['pendiente', 'presupuesto_enviado'].includes(repair.status)

  return (
    <div className="space-y-4">
      {/* Banner de cotización / aprobación pendiente */}
      {showPendingBanner && (
        <motion.section
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          className="p-5 rounded-xl border border-[#e0b45a]/35 bg-[#e0b45a]/[0.06] flex flex-col lg:flex-row lg:items-center justify-between gap-4 text-left"
        >
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-[#e0b45a]/15 border border-[#e0b45a]/30 flex items-center justify-center shrink-0">
              <AlertTriangle className="text-[#e0b45a]" size={18} />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-[#f9e6ba]">
                {repair.status === 'pendiente'
                  ? 'Solicitud pendiente de cotización y aprobación'
                  : 'Cotización enviada · Esperando confirmación del cliente'}
              </h2>
              <p className="text-xs text-[#c7cdd8] mt-1 leading-relaxed max-w-2xl">
                {repair.status === 'pendiente'
                  ? 'Define el precio total en CLP, envía la cotización por WhatsApp y aprueba la orden para pasarla a producción.'
                  : 'La cotización ya fue enviada. Cuando el cliente confirme, aprueba la orden manualmente para iniciar diseño.'}
              </p>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-end gap-2.5 shrink-0">
            <div className="space-y-1 sm:w-40">
              <label className="text-[11px] font-medium text-[#f2cf82] block">
                Precio cotización (CLP)
              </label>
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-mono text-[#7c8492]">
                  $
                </span>
                <input
                  type="text"
                  inputMode="numeric"
                  placeholder="Ej: 18000"
                  value={inputCost}
                  onChange={(e) => setInputCost(sanitizeClpInput(e.target.value))}
                  className="w-full h-9 bg-[#0c0e12] border border-white/[0.12] focus:border-[#e0b45a] rounded-lg pl-7 pr-3 text-xs text-[#f3f4f6] font-mono tabular-nums"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={onSendQuote}
                disabled={sendingQuote}
                className="h-9 px-3.5 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-[#e0b45a]/35 text-[#f2cf82] text-xs font-medium disabled:opacity-50 cursor-pointer transition-colors"
              >
                {sendingQuote
                  ? 'Guardando...'
                  : repair.status === 'presupuesto_enviado'
                    ? 'Reenviar cotización'
                    : '1. Enviar cotización'}
              </button>

              <button
                type="button"
                onClick={onApproveManual}
                disabled={!repair.repair_cost || Number(repair.repair_cost) <= 0}
                className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] disabled:opacity-40 disabled:cursor-not-allowed text-[#0b0c0f] text-xs font-semibold cursor-pointer transition-colors"
              >
                {repair.status === 'presupuesto_enviado' ? 'Aprobar manualmente' : '2. Aprobar pedido'}
              </button>

              <button
                type="button"
                onClick={onRejectRequest}
                className="h-9 px-3.5 rounded-lg bg-[#14171d] border border-rose-500/30 hover:bg-rose-500/12 text-rose-300 text-xs font-medium cursor-pointer transition-colors"
              >
                Rechazar
              </button>
            </div>
          </div>
        </motion.section>
      )}

      {/* Barra principal de cabecera */}
      <header className="bg-[#14171d] border border-white/[0.08] rounded-xl p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div className="flex items-center gap-3.5 min-w-0">
          <button
            type="button"
            onClick={onBack}
            className="w-9 h-9 rounded-lg border border-white/[0.09] bg-[#0f1116] hover:bg-[#191d25] text-[#949ba8] hover:text-white inline-flex items-center justify-center shrink-0 cursor-pointer transition-colors"
            title="Volver a órdenes"
            aria-label="Volver a órdenes"
          >
            <ArrowLeft size={16} />
          </button>

          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg sm:text-xl font-bold font-mono tabular-nums text-[#f3f4f6] tracking-tight">
                {repair.order_number}
              </h1>
              <StatusBadge status={repair.status} />
              {repair.status === 'critico' && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-rose-500/15 border border-rose-500/30 text-rose-300 text-[11px] font-medium">
                  <Flame size={11} /> Prioritario
                </span>
              )}
            </div>
            <p className="text-xs text-[#949ba8] mt-0.5">
              Registrada el{' '}
              {new Date(repair.created_at).toLocaleDateString('es-CL', {
                day: 'numeric',
                month: 'long',
                year: 'numeric',
              })}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <WhatsAppButton client={client} repair={repair} isBravo={true} />

          <button
            type="button"
            className="h-9 px-3 rounded-lg text-xs font-medium bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            onClick={() =>
              hasCatalogItems ? generateBravoOrderPDF(repair, client) : generateBravoClientPDF(repair, client)
            }
            title="Exportar recibo para el cliente"
          >
            <Download size={13} />
            <span>Recibo</span>
          </button>

          <button
            type="button"
            className="h-9 px-3 rounded-lg text-xs font-medium bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            onClick={() => generateBravoProductionPDF(repair, client)}
            title="Exportar hoja de producción interna"
          >
            <Wrench size={13} />
            <span>Guía taller</span>
          </button>

          <button
            type="button"
            className="h-9 px-3 rounded-lg text-xs font-medium bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            onClick={() => printRepairSticker(repair, client, true)}
            title="Imprimir etiqueta térmica"
          >
            <Printer size={13} />
            <span>Sticker</span>
          </button>

          {(repair.design_file_url || repair.mockup_file_url) && (
            <button
              type="button"
              className="h-9 px-3 rounded-lg text-xs font-medium bg-[#e0b45a]/10 hover:bg-[#e0b45a]/18 border border-[#e0b45a]/30 text-[#f2cf82] inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
              onClick={onDownloadAllAssets}
              disabled={downloadingFile}
              title="Descargar arte original y mockup"
            >
              <Download size={13} />
              <span>{downloadingFile ? 'Descargando...' : 'Archivos'}</span>
            </button>
          )}

          {isEditing ? (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={onCancelEdit}
                className="h-9 w-9 bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.1] rounded-lg text-[#949ba8] hover:text-white inline-flex items-center justify-center cursor-pointer transition-colors"
                title="Cancelar edición"
                aria-label="Cancelar edición"
              >
                <X size={15} />
              </button>
              <button
                type="button"
                onClick={onSave}
                disabled={saving}
                className="h-9 px-4 rounded-lg text-xs font-semibold bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer transition-colors"
              >
                <Save size={13} />
                <span>{saving ? 'Guardando...' : 'Guardar'}</span>
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={onStartEdit}
                className="h-9 px-3.5 rounded-lg text-xs font-medium bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white inline-flex items-center gap-1.5 cursor-pointer transition-colors"
              >
                <Edit2 size={13} />
                <span>Editar</span>
              </button>
              <button
                type="button"
                onClick={onCancelOrder}
                disabled={!isAdmin || cancelling || repair.status === 'cancelado'}
                className="h-9 px-3 rounded-lg border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/18 text-rose-300 disabled:opacity-35 disabled:cursor-not-allowed text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors"
                title={isAdmin ? 'Cancelar orden' : 'Solo administradores pueden cancelar'}
              >
                <Ban size={13} />
                <span>{cancelling ? 'Cancelando...' : 'Cancelar'}</span>
              </button>
            </div>
          )}
        </div>
      </header>
    </div>
  )
}
