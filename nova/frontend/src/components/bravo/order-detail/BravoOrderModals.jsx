import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { CheckCircle2, X, History, Download, DollarSign } from 'lucide-react'
import api from '../../../api/client'
import { getChecklistTemplate } from './printRepairSticker'

function sanitizeClpInput(raw) {
  return String(raw || '').replace(/[^\d]/g, '')
}

export default function BravoOrderModals({
  repair,
  inventoryItems,
  showQAModal,
  setShowQAModal,
  qaChecklist,
  setQaChecklist,
  qaComments,
  setQaComments,
  qaWasteRecords,
  setQaWasteRecords,
  onSubmitQA,
  showSplitModal,
  setShowSplitModal,
  splitRatio,
  setSplitRatio,
  onSplitOrder,
  showPaymentModal,
  setShowPaymentModal,
  paymentAmount,
  setPaymentAmount,
  paymentMethod,
  setPaymentMethod,
  onDeliverConfirm,
  lightboxImage,
  setLightboxImage,
  onDownloadFile,
}) {
  const [wasteItemId, setWasteItemId] = useState('')
  const [wasteQty, setWasteQty] = useState('1')

  const handleAddWasteRecord = () => {
    const parsedId = parseInt(wasteItemId, 10)
    const parsedQty = parseInt(wasteQty, 10)
    if (!parsedId || !parsedQty || parsedQty < 1) return
    setQaWasteRecords((prev) => [...prev, { item_id: parsedId, quantity: parsedQty }])
    setWasteItemId('')
    setWasteQty('1')
  }

  return (
    <>
      {/* Modal: Control de Calidad (QA) */}
      <AnimatePresence>
        {showQAModal && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-4 overflow-y-auto"
            onClick={() => setShowQAModal(false)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              transition={{ duration: 0.14 }}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-md shadow-[0_24px_64px_rgba(0,0,0,0.65)] space-y-4 my-8 text-left"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex justify-between items-center border-b border-white/[0.08] pb-3.5">
                <h3 className="font-bold text-base text-[#f3f4f6] flex items-center gap-2">
                  <CheckCircle2 size={17} className="text-[#e0b45a]" />
                  <span>Control de Calidad (QA)</span>
                </h3>
                <button
                  type="button"
                  onClick={() => setShowQAModal(false)}
                  className="p-1.5 hover:bg-white/[0.06] rounded-lg text-[#949ba8] hover:text-white cursor-pointer"
                  aria-label="Cerrar modal QA"
                >
                  <X size={16} />
                </button>
              </div>

              <form onSubmit={onSubmitQA} className="space-y-4 text-xs">
                <p className="text-[#949ba8] leading-relaxed">
                  Confirma cada punto de revisión física para aprobar esta orden (
                  {repair.print_technique ? repair.print_technique.toUpperCase() : 'ESTAMPADO'}):
                </p>

                <div className="space-y-3 bg-[#0f1116] border border-white/[0.07] p-4 rounded-xl">
                  {(() => {
                    const template = getChecklistTemplate(repair?.device_type, repair?.print_technique)
                    return Object.keys(template).map((key) => (
                      <label key={key} className="flex items-start gap-2.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={Boolean(qaChecklist[key])}
                          onChange={(e) =>
                            setQaChecklist({ ...qaChecklist, [key]: e.target.checked })
                          }
                          className="w-4 h-4 rounded mt-0.5 accent-[#e0b45a] cursor-pointer"
                        />
                        <div className="text-left">
                          <p className="font-semibold text-[#f3f4f6] leading-snug">
                            {template[key].label}
                          </p>
                          <p className="text-[11px] text-[#949ba8] mt-0.5">{template[key].desc}</p>
                        </div>
                      </label>
                    ))
                  })()}
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#d6dbe3] block">
                    Comentarios de auditoría (opcional)
                  </label>
                  <input
                    type="text"
                    placeholder="Ej: Costura reforzada, logo centrado."
                    value={qaComments}
                    onChange={(e) => setQaComments(e.target.value)}
                    className="w-full h-9 bg-[#0c0e12] border border-white/[0.1] rounded-lg px-3 text-xs text-[#f3f4f6] placeholder-[#646b78]"
                  />
                </div>

                {/* Registro de mermas */}
                <div className="pt-3.5 border-t border-white/[0.08] space-y-2.5">
                  <div>
                    <h4 className="text-xs font-semibold text-[#f3f4f6]">
                      Registro de mermas / defectos
                    </h4>
                    <p className="text-[11px] text-[#7c8492] mt-0.5">
                      Descuenta automáticamente prendas o insumos dañados durante la producción.
                    </p>
                  </div>

                  {qaWasteRecords.length > 0 && (
                    <div className="space-y-1.5">
                      {qaWasteRecords.map((wr, i) => {
                        const item = inventoryItems.find((it) => it.id === wr.item_id)
                        return (
                          <div
                            key={i}
                            className="flex items-center justify-between bg-[#0f1116] px-3 py-2 rounded-lg border border-rose-500/25"
                          >
                            <span className="text-rose-300 font-medium">
                              {item ? item.name : 'Insumo'} (x{wr.quantity})
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setQaWasteRecords((prev) => prev.filter((_, idx) => idx !== i))
                              }
                              className="text-[#949ba8] hover:text-rose-300 cursor-pointer"
                              aria-label="Quitar merma"
                            >
                              <X size={14} />
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  )}

                  <div className="flex gap-2 items-center">
                    <select
                      value={wasteItemId}
                      onChange={(e) => setWasteItemId(e.target.value)}
                      className="h-9 bg-[#0c0e12] border border-white/[0.1] px-2.5 text-[#f3f4f6] rounded-lg flex-1 text-xs"
                    >
                      <option value="">Seleccionar insumo dañado...</option>
                      {inventoryItems
                        .filter((item) => item.category?.toLowerCase() === 'insumo')
                        .map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.name} (Stock: {item.stock})
                          </option>
                        ))}
                    </select>
                    <input
                      type="number"
                      min="1"
                      step="1"
                      value={wasteQty}
                      onChange={(e) => setWasteQty(e.target.value)}
                      className="h-9 bg-[#0c0e12] border border-white/[0.1] px-2 text-[#f3f4f6] rounded-lg w-16 text-center font-mono tabular-nums"
                    />
                    <button
                      type="button"
                      onClick={handleAddWasteRecord}
                      disabled={!wasteItemId}
                      className="h-9 px-3 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-rose-300 disabled:opacity-40 font-medium cursor-pointer transition-colors"
                    >
                      Añadir
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  className="w-full h-10 bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] font-semibold text-xs rounded-lg transition-colors cursor-pointer"
                >
                  Registrar inspección
                </button>
              </form>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Modal: Dividir Orden (Split) */}
      <AnimatePresence>
        {showSplitModal && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-4"
            onClick={() => setShowSplitModal(false)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              transition={{ duration: 0.14 }}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-sm shadow-[0_24px_64px_rgba(0,0,0,0.65)] space-y-4 text-left"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex justify-between items-center border-b border-white/[0.08] pb-3.5">
                <h3 className="font-bold text-base text-[#f3f4f6] flex items-center gap-2">
                  <History size={16} className="text-[#e0b45a]" />
                  <span>Dividir Orden</span>
                </h3>
                <button
                  type="button"
                  onClick={() => setShowSplitModal(false)}
                  className="p-1.5 hover:bg-white/[0.06] rounded-lg text-[#949ba8] hover:text-white cursor-pointer"
                  aria-label="Cerrar modal dividir"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="space-y-4 text-xs">
                <p className="text-[#949ba8] leading-relaxed">
                  El sistema generará un lote parcial independiente para despachar de forma anticipada.
                </p>

                <div className="space-y-2.5 bg-[#0f1116] border border-white/[0.07] p-3.5 rounded-xl">
                  <label className="text-xs font-medium text-[#f2cf82] block">
                    Proporción para el nuevo lote
                  </label>
                  <div className="flex items-center gap-3">
                    <input
                      type="range"
                      min="0.1"
                      max="0.9"
                      step="0.05"
                      value={splitRatio}
                      onChange={(e) => setSplitRatio(parseFloat(e.target.value))}
                      className="flex-1 h-1.5 bg-white/[0.1] rounded-lg cursor-pointer accent-[#e0b45a]"
                    />
                    <span className="font-mono tabular-nums font-semibold text-xs bg-[#14171d] border border-white/[0.09] px-2.5 py-1 rounded-md text-[#e0b45a]">
                      {(splitRatio * 100).toFixed(0)}%
                    </span>
                  </div>
                  <p className="text-[11px] text-[#7c8492]">
                    {repair.order_number}-A conserva {((1 - splitRatio) * 100).toFixed(0)}% ·{' '}
                    {repair.order_number}-B recibe {(splitRatio * 100).toFixed(0)}%
                  </p>
                </div>

                <div className="p-3.5 bg-[#e0b45a]/[0.06] border border-[#e0b45a]/25 rounded-xl space-y-1.5">
                  <p className="font-semibold text-[11px] text-[#f2cf82]">Lotes resultantes</p>
                  <ul className="space-y-1 text-[11px] font-mono tabular-nums text-[#d6dbe3]">
                    <li>
                      {repair.order_number}-A: $
                      {Math.round(parseFloat(repair?.repair_cost || 0) * (1 - splitRatio)).toLocaleString(
                        'es-CL'
                      )}{' '}
                      (abono $
                      {Math.round(parseFloat(repair?.deposit || 0) * (1 - splitRatio)).toLocaleString(
                        'es-CL'
                      )}
                      )
                    </li>
                    <li>
                      {repair.order_number}-B: $
                      {Math.round(parseFloat(repair?.repair_cost || 0) * splitRatio).toLocaleString(
                        'es-CL'
                      )}{' '}
                      (abono $
                      {Math.round(parseFloat(repair?.deposit || 0) * splitRatio).toLocaleString(
                        'es-CL'
                      )}
                      )
                    </li>
                  </ul>
                </div>

                <div className="flex gap-2.5 pt-1">
                  <button
                    type="button"
                    onClick={() => {
                      setShowSplitModal(false)
                      setSplitRatio(0.5)
                    }}
                    className="flex-1 h-9 bg-[#0f1116] hover:bg-white/[0.05] border border-white/[0.1] text-[#c7cdd8] font-medium rounded-lg cursor-pointer transition-colors"
                  >
                    Cancelar
                  </button>
                  <button
                    type="button"
                    onClick={onSplitOrder}
                    className="flex-1 h-9 bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] font-semibold rounded-lg cursor-pointer transition-colors"
                  >
                    Confirmar división
                  </button>
                </div>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Modal: Registrar Entrega y Pago */}
      <AnimatePresence>
        {showPaymentModal && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-4"
            onClick={() => setShowPaymentModal(false)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              transition={{ duration: 0.14 }}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-sm shadow-[0_24px_64px_rgba(0,0,0,0.65)] space-y-4 text-left"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex justify-between items-center border-b border-white/[0.08] pb-3.5">
                <h3 className="font-bold text-base text-[#f3f4f6] flex items-center gap-2">
                  <DollarSign size={17} className="text-emerald-400" />
                  <span>Registrar Entrega y Pago</span>
                </h3>
                <button
                  type="button"
                  onClick={() => setShowPaymentModal(false)}
                  className="p-1.5 hover:bg-white/[0.06] rounded-lg text-[#949ba8] hover:text-white cursor-pointer"
                  aria-label="Cerrar modal de pago"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="bg-[#0f1116] border border-white/[0.07] p-4 rounded-xl space-y-2 text-xs font-mono tabular-nums">
                <div className="flex justify-between text-[#949ba8]">
                  <span>Precio final</span>
                  <span className="font-semibold text-[#f3f4f6]">
                    ${parseFloat(repair?.repair_cost || 0).toLocaleString('es-CL')}
                  </span>
                </div>
                <div className="flex justify-between text-[#949ba8]">
                  <span>Abono recibido</span>
                  <span className="font-semibold text-emerald-400">
                    -${parseFloat(repair?.deposit || 0).toLocaleString('es-CL')}
                  </span>
                </div>
                <div className="border-t border-white/[0.07] pt-2 flex justify-between font-semibold">
                  <span className="text-[#d6dbe3]">Saldo sugerido</span>
                  <span className="text-[#e0b45a]">
                    $
                    {Math.max(
                      0,
                      parseFloat(repair?.repair_cost || 0) - parseFloat(repair?.deposit || 0)
                    ).toLocaleString('es-CL')}
                  </span>
                </div>
              </div>

              <div className="space-y-3">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#d6dbe3] block">
                    Monto pagado (CLP)
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-mono text-[#7c8492]">
                      $
                    </span>
                    <input
                      type="text"
                      inputMode="numeric"
                      value={paymentAmount}
                      onChange={(e) => setPaymentAmount(sanitizeClpInput(e.target.value))}
                      className="w-full h-10 bg-[#0c0e12] border border-white/[0.1] rounded-lg pl-7 pr-3 text-sm text-[#f3f4f6] font-mono tabular-nums font-semibold"
                      placeholder="0"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#d6dbe3] block">Método de pago</label>
                  <select
                    value={paymentMethod}
                    onChange={(e) => setPaymentMethod(e.target.value)}
                    className="w-full h-10 bg-[#0c0e12] border border-white/[0.1] rounded-lg px-3 text-xs text-[#f3f4f6]"
                  >
                    <option value="efectivo">Efectivo</option>
                    <option value="debito">Débito (POS)</option>
                    <option value="transferencia">Transferencia bancaria</option>
                    <option value="credito">Crédito</option>
                  </select>
                </div>
              </div>

              <div className="flex gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setShowPaymentModal(false)}
                  className="flex-1 h-10 bg-[#0f1116] hover:bg-white/[0.05] border border-white/[0.1] text-[#c7cdd8] font-medium rounded-lg text-xs cursor-pointer transition-colors"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={onDeliverConfirm}
                  disabled={paymentAmount === ''}
                  className="flex-1 h-10 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded-lg text-xs disabled:opacity-40 cursor-pointer transition-colors"
                >
                  Confirmar entrega
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Lightbox de Imagen */}
      <AnimatePresence>
        {lightboxImage && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 backdrop-blur-sm p-4"
            onClick={() => setLightboxImage(null)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              transition={{ duration: 0.14 }}
              className="relative max-w-4xl max-h-[90vh] flex flex-col items-center justify-center"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="absolute top-3 right-3 flex items-center gap-2 z-10">
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation()
                    const isMockup = lightboxImage === repair?.mockup_file_url
                    onDownloadFile(
                      lightboxImage,
                      `${repair?.order_number}_${isMockup ? 'mockup_3d' : 'arte_original'}`
                    )
                  }}
                  className="h-9 w-9 bg-[#14171d]/90 hover:bg-[#e0b45a] text-[#e0b45a] hover:text-[#0b0c0f] rounded-lg cursor-pointer border border-[#e0b45a]/40 inline-flex items-center justify-center transition-colors"
                  title="Descargar en alta resolución"
                  aria-label="Descargar imagen"
                >
                  <Download size={16} />
                </button>
                <button
                  type="button"
                  onClick={() => setLightboxImage(null)}
                  className="h-9 w-9 bg-[#14171d]/90 hover:bg-white/15 text-white rounded-lg cursor-pointer border border-white/15 inline-flex items-center justify-center transition-colors"
                  title="Cerrar"
                  aria-label="Cerrar visor"
                >
                  <X size={16} />
                </button>
              </div>

              <img
                src={
                  lightboxImage.startsWith('http')
                    ? lightboxImage
                    : `${api.defaults.baseURL}${lightboxImage}`
                }
                alt="Imagen ampliada"
                className="max-w-full max-h-[84vh] object-contain rounded-xl border border-white/[0.12]"
              />
              <p className="text-xs text-[#949ba8] mt-3 font-mono bg-[#14171d] px-4 py-1.5 rounded-full border border-white/[0.1]">
                {repair.order_number} · Visualización de archivo
              </p>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </>
  )
}
