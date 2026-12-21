import { useState, useRef } from 'react'
import { motion } from 'framer-motion'
import { Upload, X, Download, FileText, AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react'
import { bulkUploadInventory, downloadInventoryTemplate } from '../../../api/inventory'
import { parseError } from '../../../utils/errors'

export default function BulkUploadModal({ onClose, onSuccess }) {
  const [file, setFile] = useState(null)
  const [dragging, setDragging] = useState(false)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const fileInputRef = useRef(null)

  const validateAndSetFile = (f) => {
    const ext = f.name.split('.').pop().toLowerCase()
    if (!['csv', 'xlsx', 'xls'].includes(ext)) {
      setError('Formato no permitido. Usa archivos .CSV o .XLSX (Excel).')
      setFile(null)
      return
    }
    setError('')
    setResult(null)
    setFile(f)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setDragging(false)
    const droppedFile = e.dataTransfer.files?.[0]
    if (droppedFile) validateAndSetFile(droppedFile)
  }

  const handleUpload = async () => {
    if (!file) return
    setLoading(true)
    setError('')
    try {
      const res = await bulkUploadInventory(file, 'bravo')
      setResult(res.data)
      onSuccess?.()
    } catch (err) {
      setError(parseError(err, 'Error al procesar el archivo'))
    } finally {
      setLoading(false)
    }
  }

  const handleDownloadTemplate = async () => {
    try {
      await downloadInventoryTemplate('bravo')
    } catch {
      setError('No se pudo descargar la plantilla CSV.')
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-xs"
      onClick={onClose}
    >
      <motion.div
        initial={{ scale: 0.96, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        exit={{ scale: 0.96, opacity: 0 }}
        transition={{ duration: 0.14 }}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl bg-[#14171d] border border-white/[0.12] rounded-2xl p-6 shadow-[0_24px_64px_rgba(0,0,0,0.65)] space-y-5 text-left max-h-[90vh] overflow-y-auto bravo-scrollbar"
      >
        <div className="flex items-start justify-between border-b border-white/[0.08] pb-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-[#e0b45a]/12 border border-[#e0b45a]/30 text-[#e0b45a]">
              <Upload size={18} />
            </div>
            <div>
              <h2 className="text-base font-bold text-[#f3f4f6]">Importación Masiva</h2>
              <p className="text-xs text-[#949ba8] mt-0.5">
                Carga productos e insumos mediante CSV o Excel (.xlsx)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 text-[#949ba8] hover:text-white rounded-lg hover:bg-white/[0.06] transition-colors cursor-pointer"
            aria-label="Cerrar modal"
          >
            <X size={16} />
          </button>
        </div>

        {/* Plantilla */}
        <div className="p-3.5 bg-[#0f1116] border border-white/[0.08] rounded-xl flex items-center justify-between gap-3">
          <div className="text-xs space-y-0.5">
            <p className="text-[#f3f4f6] font-medium">¿Necesitas la estructura de columnas?</p>
            <p className="text-[#949ba8] text-[11px]">
              Descarga la plantilla oficial con ejemplos de insumos y mercancía.
            </p>
          </div>
          <button
            type="button"
            onClick={handleDownloadTemplate}
            className="h-8 px-3 rounded-lg text-xs font-medium text-[#f2cf82] border border-[#e0b45a]/35 bg-[#e0b45a]/10 hover:bg-[#e0b45a]/18 inline-flex items-center gap-1.5 cursor-pointer shrink-0 transition-colors"
          >
            <Download size={13} />
            <span>Plantilla CSV</span>
          </button>
        </div>

        {/* Zona Drag & Drop */}
        {!result && (
          <div
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors flex flex-col items-center justify-center space-y-3 ${
              dragging
                ? 'border-[#e0b45a] bg-[#e0b45a]/10'
                : file
                  ? 'border-emerald-500/50 bg-emerald-500/[0.05]'
                  : 'border-white/[0.12] hover:border-[#e0b45a]/45 bg-[#0c0e12]'
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv, .xlsx, .xls"
              onChange={(e) => {
                const selected = e.target.files?.[0]
                if (selected) validateAndSetFile(selected)
              }}
              className="hidden"
            />

            {file ? (
              <>
                <div className="p-3 rounded-xl bg-emerald-500/15 text-emerald-400 border border-emerald-500/25">
                  <FileText size={24} />
                </div>
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-[#f3f4f6] font-mono">{file.name}</p>
                  <p className="text-xs text-[#949ba8]">
                    {(file.size / 1024).toFixed(1)} KB · Listo para importar
                  </p>
                </div>
                <span className="text-[11px] text-emerald-400 font-medium">
                  Haz clic para cambiar de archivo
                </span>
              </>
            ) : (
              <>
                <div className="p-3 rounded-xl bg-[#14171d] text-[#e0b45a] border border-white/[0.08]">
                  <Upload size={24} />
                </div>
                <div className="space-y-1">
                  <p className="text-sm font-medium text-[#f3f4f6]">
                    Arrastra tu archivo aquí o{' '}
                    <span className="text-[#e0b45a] underline underline-offset-2">selecciónalo</span>
                  </p>
                  <p className="text-xs text-[#7c8492] font-mono">
                    Formatos soportados: .CSV o .XLSX
                  </p>
                </div>
              </>
            )}
          </div>
        )}

        {error && (
          <div className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-rose-200 text-xs flex items-center gap-2">
            <AlertCircle size={15} className="text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {result && (
          <div className="space-y-4">
            <div className="p-4 bg-emerald-500/[0.06] border border-emerald-500/30 rounded-xl space-y-3">
              <div className="flex items-center gap-2 text-emerald-300 font-semibold text-sm">
                <CheckCircle2 size={17} />
                <span>Importación completada</span>
              </div>
              <div className="grid grid-cols-3 gap-2.5 text-center">
                <div className="bg-[#0f1116] p-3 rounded-lg border border-white/[0.06]">
                  <p className="text-[11px] text-[#949ba8]">Creados</p>
                  <p className="text-lg font-bold text-emerald-400 font-mono tabular-nums mt-0.5">
                    +{result.created}
                  </p>
                </div>
                <div className="bg-[#0f1116] p-3 rounded-lg border border-white/[0.06]">
                  <p className="text-[11px] text-[#949ba8]">Actualizados</p>
                  <p className="text-lg font-bold text-[#e0b45a] font-mono tabular-nums mt-0.5">
                    {result.updated}
                  </p>
                </div>
                <div className="bg-[#0f1116] p-3 rounded-lg border border-white/[0.06]">
                  <p className="text-[11px] text-[#949ba8]">Procesados</p>
                  <p className="text-lg font-bold text-[#f3f4f6] font-mono tabular-nums mt-0.5">
                    {result.total_processed}
                  </p>
                </div>
              </div>
            </div>

            {result.errors && result.errors.length > 0 && (
              <div className="p-3.5 bg-amber-500/[0.06] border border-amber-500/25 rounded-xl space-y-2">
                <p className="text-xs text-amber-300 font-semibold">
                  Observaciones en {result.errors.length} fila(s):
                </p>
                <div className="max-h-32 overflow-y-auto space-y-1 pr-1 text-[11px] font-mono text-[#d6dbe3] bravo-scrollbar">
                  {result.errors.map((err, idx) => (
                    <div
                      key={idx}
                      className="bg-[#0c0e12] px-2.5 py-1.5 rounded border border-white/[0.06]"
                    >
                      Fila {err.row}: {err.error}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        <div className="flex gap-2.5 pt-2 border-t border-white/[0.08]">
          {!result ? (
            <>
              <button
                type="button"
                onClick={onClose}
                disabled={loading}
                className="px-5 h-10 rounded-lg text-xs font-medium text-[#c7cdd8] bg-[#0f1116] hover:bg-white/[0.05] border border-white/[0.1] transition-colors cursor-pointer"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleUpload}
                disabled={!file || loading}
                className={`flex-1 h-10 text-xs font-semibold rounded-lg transition-colors inline-flex items-center justify-center gap-2 ${
                  !file || loading
                    ? 'bg-white/[0.06] text-[#646b78] cursor-not-allowed'
                    : 'bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] cursor-pointer'
                }`}
              >
                {loading ? (
                  <>
                    <RefreshCw size={14} className="animate-spin" />
                    <span>Procesando archivo...</span>
                  </>
                ) : (
                  <>
                    <Upload size={14} />
                    <span>Importar al catálogo</span>
                  </>
                )}
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={onClose}
              className="w-full h-10 bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] font-semibold text-xs rounded-lg transition-colors cursor-pointer"
            >
              Finalizar
            </button>
          )}
        </div>
      </motion.div>
    </motion.div>
  )
}
