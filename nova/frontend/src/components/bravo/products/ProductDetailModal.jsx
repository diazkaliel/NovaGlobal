import { useEffect, useRef } from 'react'
import { motion } from 'framer-motion'
import { X, Image as ImageIcon, AlertCircle, TrendingUp, TrendingDown } from 'lucide-react'
import JsBarcode from 'jsbarcode'
import api from '../../../api/client'

export default function ProductDetailModal({ item, onClose, onEdit }) {
  const barcodeRef = useRef(null)

  useEffect(() => {
    if (barcodeRef.current && item?.barcode) {
      try {
        JsBarcode(barcodeRef.current, item.barcode, {
          format: 'CODE128',
          width: 1.5,
          height: 44,
          displayValue: true,
          fontSize: 11,
          margin: 8,
          background: '#ffffff',
          lineColor: '#000000',
        })
      } catch (err) {
        console.error('Error generating barcode:', err)
      }
    }
  }, [item])

  if (!item) return null

  const isLow = item.stock <= item.min_stock
  const profit = Number(item.sale_price) - Number(item.cost_price)
  const margin = Number(item.cost_price) > 0 ? (profit / Number(item.cost_price)) * 100 : 0
  const inventoryValue = item.stock * Number(item.sale_price)

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-4 overflow-y-auto"
      onClick={onClose}
    >
      <motion.div
        initial={{ opacity: 0, y: 12, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 12, scale: 0.97 }}
        transition={{ duration: 0.14 }}
        onClick={(e) => e.stopPropagation()}
        className="bg-[#14171d] border border-white/[0.12] rounded-2xl p-6 w-full max-w-lg shadow-[0_24px_64px_rgba(0,0,0,0.65)] my-8 text-left space-y-5"
      >
        <div className="flex justify-between items-center border-b border-white/[0.08] pb-3.5">
          <span
            className={`px-2.5 py-1 rounded-md text-[11px] font-medium border ${
              item.category === 'insumo'
                ? 'bg-[#e0b45a]/12 border-[#e0b45a]/30 text-[#f2cf82]'
                : 'bg-emerald-500/12 border-emerald-400/25 text-emerald-300'
            }`}
          >
            {item.category === 'insumo' ? 'Insumo de Taller' : 'Producto de Venta'}
          </span>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 hover:bg-white/[0.06] text-[#949ba8] hover:text-white rounded-lg transition-colors cursor-pointer"
            aria-label="Cerrar detalle"
          >
            <X size={16} />
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-12 gap-5">
          <div className="sm:col-span-5 w-full h-44 bg-[#0c0e12] border border-white/[0.08] rounded-xl overflow-hidden flex items-center justify-center p-2.5 relative">
            {item.image_url ? (
              <img
                src={
                  item.image_url.startsWith('http')
                    ? item.image_url
                    : `${api.defaults.baseURL}${item.image_url}`
                }
                alt={item.name}
                className="object-contain w-full h-full max-h-40 rounded"
              />
            ) : (
              <div className="flex flex-col items-center gap-1.5 text-[#646b78]">
                <ImageIcon size={32} />
                <span className="text-[11px] font-mono">Sin imagen</span>
              </div>
            )}
            {isLow && (
              <div className="absolute top-2 right-2 bg-rose-500/15 border border-rose-500/35 text-rose-300 px-2 py-0.5 rounded-md text-[10px] font-medium inline-flex items-center gap-1">
                <AlertCircle size={11} />
                Stock crítico
              </div>
            )}
          </div>

          <div className="sm:col-span-7 space-y-4 flex flex-col justify-between">
            <div>
              <h2 className="text-base font-bold text-[#f3f4f6] leading-snug">{item.name}</h2>
              <p className="text-xs text-[#7c8492] mt-0.5">Ficha de inventario Bravo</p>
            </div>

            <div className="grid grid-cols-2 gap-2.5 bg-[#0f1116] border border-white/[0.07] p-3 rounded-xl">
              <div>
                <p className="text-[11px] text-[#7c8492]">Stock actual</p>
                <p
                  className={`text-base font-bold font-mono tabular-nums mt-0.5 ${
                    isLow ? 'text-rose-400' : 'text-[#f3f4f6]'
                  }`}
                >
                  {item.stock} uds
                </p>
              </div>
              <div>
                <p className="text-[11px] text-[#7c8492]">Stock mínimo</p>
                <p className="text-base font-bold font-mono tabular-nums text-[#c7cdd8] mt-0.5">
                  {item.min_stock} uds
                </p>
              </div>
            </div>

            <div className="space-y-1.5 text-xs">
              <div className="flex justify-between items-center border-b border-white/[0.06] pb-1.5">
                <span className="text-[#949ba8]">Costo unitario</span>
                <span className="font-semibold text-[#d6dbe3] font-mono tabular-nums">
                  ${Number(item.cost_price).toLocaleString('es-CL')}
                </span>
              </div>
              <div className="flex justify-between items-center border-b border-white/[0.06] pb-1.5">
                <span className="text-[#949ba8]">Precio de venta</span>
                <span className="font-semibold text-[#e0b45a] font-mono tabular-nums">
                  ${Number(item.sale_price).toLocaleString('es-CL')}
                </span>
              </div>
              {item.category === 'mercancia' && (
                <>
                  <div className="flex justify-between items-center border-b border-white/[0.06] pb-1.5">
                    <span className="text-[#949ba8]">Margen estimado</span>
                    <span
                      className={`font-semibold inline-flex items-center gap-1 font-mono tabular-nums ${
                        profit >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {profit >= 0 ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
                      ${profit.toLocaleString('es-CL')} ({margin.toFixed(0)}%)
                    </span>
                  </div>
                  <div className="flex justify-between items-center">
                    <span className="text-[#949ba8]">Valor total en stock</span>
                    <span className="font-semibold text-[#f2cf82] font-mono tabular-nums">
                      ${inventoryValue.toLocaleString('es-CL')}
                    </span>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Receta de Insumos */}
        {item.recipe_items && item.recipe_items.length > 0 && (
          <div className="bg-[#0f1116] border border-white/[0.08] p-3.5 rounded-xl space-y-2">
            <span className="text-xs font-semibold text-[#f2cf82] block">
              Insumos descontados por unidad (Receta)
            </span>
            <div className="space-y-1.5">
              {item.recipe_items.map((rec) => (
                <div
                  key={rec.id}
                  className="flex justify-between items-center text-xs border-b border-white/[0.05] last:border-b-0 pb-1.5 last:pb-0"
                >
                  <span className="text-[#d6dbe3]">
                    {rec.insumo_name || `Insumo ID: ${rec.insumo_id}`}
                  </span>
                  <span className="text-[#e0b45a] font-mono tabular-nums font-semibold">
                    {rec.quantity} ud(s)
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Código de barras sobre fondo blanco para lectura óptica */}
        {item.barcode && (
          <div className="bg-[#0f1116] border border-white/[0.08] p-4 rounded-xl flex flex-col items-center justify-center space-y-2">
            <span className="text-[11px] font-medium text-[#949ba8]">Código de barras</span>
            <div className="bg-white p-2 rounded-lg">
              <svg ref={barcodeRef} />
            </div>
          </div>
        )}

        <div className="flex gap-2.5 pt-2 border-t border-white/[0.08]">
          {!item.archived_at && (
            <button
              type="button"
              onClick={() => {
                onEdit(item)
                onClose()
              }}
              className="flex-1 h-10 bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] font-semibold text-xs rounded-lg transition-colors cursor-pointer"
            >
              Editar elemento
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="px-6 h-10 rounded-lg text-xs font-medium text-[#c7cdd8] bg-[#0f1116] hover:bg-white/[0.05] border border-white/[0.1] transition-colors cursor-pointer"
          >
            Cerrar
          </button>
        </div>
      </motion.div>
    </motion.div>
  )
}
