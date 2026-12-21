import { useState, useRef } from 'react'
import { motion } from 'framer-motion'
import { X, Trash2, Upload, Wrench, ShoppingBag } from 'lucide-react'
import {
  createBravoInventoryItem as createInventoryItem,
  updateBravoInventoryItem as updateInventoryItem,
} from '../../../api/bravo'
import { parseError } from '../../../utils/errors'
import api from '../../../api/client'

const inputClass =
  'w-full h-10 bg-[#0c0e12] border border-white/[0.1] hover:border-white/[0.18] focus:border-[#e0b45a]/65 rounded-lg px-3.5 text-xs text-[#f3f4f6] placeholder-[#646b78] transition-colors'

function Field({ label, required, children }) {
  return (
    <div className="space-y-1.5 text-left">
      <label className="text-xs font-medium text-[#d6dbe3] block">
        {label} {required && <span className="text-[#e0b45a]">*</span>}
      </label>
      {children}
    </div>
  )
}

export default function ProductFormModal({
  item,
  defaultCategory = 'insumo',
  availableInsumos = [],
  onClose,
  onUpdated,
}) {
  const fileInputRef = useRef(null)
  const [uploading, setUploading] = useState(false)
  const [form, setForm] = useState({
    name: item?.name || '',
    category: item?.category || defaultCategory,
    stock: item?.stock !== undefined ? item.stock : 0,
    min_stock: item?.min_stock !== undefined ? item.min_stock : 5,
    cost_price: item?.cost_price ?? '',
    sale_price: item?.sale_price ?? '',
    image_url: item?.image_url || '',
  })

  const [recipe, setRecipe] = useState(() => {
    if (item?.recipe_items && item.recipe_items.length > 0) {
      return item.recipe_items.map((r) => ({
        insumo_id: r.insumo_id.toString(),
        quantity: r.quantity || 1,
      }))
    }
    return []
  })

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const isEdit = Boolean(item)

  const calculatedInsumosCost = recipe.reduce((sum, r) => {
    const found = availableInsumos.find((i) => i.id.toString() === r.insumo_id.toString())
    if (!found) return sum
    return sum + Number(found.cost_price || 0) * (Number(r.quantity) || 0)
  }, 0)

  const handleAddRecipeItem = () => {
    if (!availableInsumos || availableInsumos.length === 0) return
    setRecipe((prev) => [...prev, { insumo_id: availableInsumos[0].id.toString(), quantity: 1 }])
  }

  const handleRemoveRecipeItem = (index) => {
    setRecipe((prev) => prev.filter((_, i) => i !== index))
  }

  const handleRecipeChange = (index, field, value) => {
    setRecipe((prev) => {
      const copy = [...prev]
      copy[index] = { ...copy[index], [field]: value }
      return copy
    })
  }

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return

    setUploading(true)
    setError('')
    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await api.post('/inventory/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      setForm((prev) => ({ ...prev, image_url: res.data.url }))
    } catch (err) {
      setError(parseError(err, 'Error al subir la imagen'))
    } finally {
      setUploading(false)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)

    const cost = parseFloat(form.cost_price)
    const sale = form.category === 'insumo' && form.sale_price === '' ? 0 : Number(form.sale_price)

    if (!Number.isFinite(cost) || !Number.isFinite(sale) || cost < 0 || sale < 0) {
      setError('Los precios deben ser valores numéricos iguales o mayores a cero.')
      setLoading(false)
      return
    }
    if (form.category === 'mercancia' && sale < cost) {
      setError('El precio de venta no puede ser menor al precio de costo.')
      setLoading(false)
      return
    }

    try {
      const formattedRecipe =
        form.category === 'mercancia'
          ? recipe
              .filter((r) => r.insumo_id)
              .map((r) => ({
                insumo_id: parseInt(r.insumo_id, 10),
                quantity: parseFloat(r.quantity) || 1.0,
              }))
          : []

      const payload = {
        name: form.name,
        category: form.category,
        stock: parseInt(form.stock, 10) || 0,
        min_stock: parseInt(form.min_stock, 10) || 0,
        cost_price: cost,
        sale_price: sale,
        image_url: form.image_url || null,
        system: 'bravo',
        recipe: formattedRecipe,
      }

      if (isEdit) {
        await updateInventoryItem(item.id, payload)
      } else {
        await createInventoryItem(payload)
      }
      onUpdated()
    } catch (err) {
      setError(parseError(err, 'Error al guardar el producto'))
    } finally {
      setLoading(false)
    }
  }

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
        className="bg-[#14171d] border border-white/[0.12] rounded-2xl p-6 w-full max-w-lg shadow-[0_24px_64px_rgba(0,0,0,0.65)] my-8 text-left max-h-[90vh] overflow-y-auto bravo-scrollbar"
      >
        <div className="flex justify-between items-center mb-5 border-b border-white/[0.08] pb-4">
          <div>
            <h2 className="text-base font-bold text-[#f3f4f6]">
              {isEdit ? 'Editar Producto / Insumo' : 'Nuevo Elemento de Inventario'}
            </h2>
            <p className="text-xs text-[#949ba8] mt-0.5">
              Define stock, precios en CLP y receta de materiales si corresponde.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 hover:bg-white/[0.06] text-[#949ba8] hover:text-white rounded-lg transition-colors cursor-pointer"
            aria-label="Cerrar modal"
          >
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <Field label="Nombre del elemento" required>
            <input
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Ej: Polera Negra Algodón 100% Talla L"
              required
              className={inputClass}
            />
          </Field>

          <Field label="Categoría" required>
            <div className="grid grid-cols-2 gap-2.5">
              {[
                { value: 'mercancia', label: 'Producto de Venta', icon: ShoppingBag },
                { value: 'insumo', label: 'Insumo de Taller', icon: Wrench },
              ].map((cat) => {
                const Icon = cat.icon
                const active = form.category === cat.value
                return (
                  <button
                    key={cat.value}
                    type="button"
                    onClick={() => setForm({ ...form, category: cat.value })}
                    className={`h-10 px-3 rounded-lg text-xs font-medium border transition-colors cursor-pointer inline-flex items-center justify-center gap-2 ${
                      active
                        ? 'bg-[#e0b45a]/14 border-[#e0b45a]/45 text-[#f9e6ba] font-semibold'
                        : 'bg-[#0f1116] border-white/[0.08] text-[#949ba8] hover:text-white hover:border-white/[0.15]'
                    }`}
                  >
                    <Icon size={14} className={active ? 'text-[#e0b45a]' : 'text-[#6e7684]'} />
                    <span>{cat.label}</span>
                  </button>
                )
              })}
            </div>
          </Field>

          {/* Receta de Insumos para Productos de Venta */}
          {form.category === 'mercancia' && (
            <div className="bg-[#0f1116] border border-white/[0.08] rounded-xl p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h4 className="text-xs font-semibold text-[#f3f4f6]">
                    Insumos vinculados (Receta)
                  </h4>
                  <p className="text-[11px] text-[#7c8492] mt-0.5">
                    Se descuentan automáticamente del stock al vender una unidad.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleAddRecipeItem}
                  disabled={!availableInsumos || availableInsumos.length === 0}
                  className="px-2.5 py-1.5 rounded-lg bg-[#e0b45a]/12 border border-[#e0b45a]/30 text-[#f2cf82] hover:bg-[#e0b45a]/20 text-[11px] font-medium transition-colors cursor-pointer disabled:opacity-40 shrink-0"
                >
                  + Agregar insumo
                </button>
              </div>

              {recipe.length === 0 ? (
                <p className="text-xs text-[#646b78] py-1">
                  Sin insumos asociados todavía.
                </p>
              ) : (
                <div className="space-y-2 max-h-44 overflow-y-auto pr-1 bravo-scrollbar">
                  {recipe.map((rItem, idx) => (
                    <div
                      key={idx}
                      className="flex items-center gap-2 bg-[#14171d] border border-white/[0.07] rounded-lg p-2"
                    >
                      <select
                        value={rItem.insumo_id}
                        onChange={(e) => handleRecipeChange(idx, 'insumo_id', e.target.value)}
                        className="flex-1 h-8 bg-[#0c0e12] border border-white/[0.09] rounded-md px-2 text-xs text-[#f3f4f6]"
                      >
                        {availableInsumos.map((ins) => (
                          <option key={ins.id} value={ins.id}>
                            {ins.name} (Stock: {ins.stock} · Costo: $
                            {Number(ins.cost_price).toLocaleString('es-CL')})
                          </option>
                        ))}
                      </select>

                      <input
                        type="number"
                        min="0.1"
                        step="0.1"
                        value={rItem.quantity}
                        onChange={(e) => handleRecipeChange(idx, 'quantity', e.target.value)}
                        className="w-20 h-8 bg-[#0c0e12] border border-white/[0.09] rounded-md px-2 text-xs text-[#f3f4f6] text-center font-mono tabular-nums"
                        title="Cantidad consumida por unidad"
                      />

                      <button
                        type="button"
                        onClick={() => handleRemoveRecipeItem(idx)}
                        className="p-1.5 text-[#949ba8] hover:text-rose-400 hover:bg-rose-500/10 rounded-md transition-colors cursor-pointer"
                        title="Quitar de la receta"
                        aria-label="Quitar insumo"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {recipe.length > 0 && (
                <div className="pt-2.5 border-t border-white/[0.07] flex items-center justify-between text-xs">
                  <span className="text-[#949ba8]">
                    Costo estimado receta:{' '}
                    <strong className="text-[#f2cf82] font-mono tabular-nums">
                      ${calculatedInsumosCost.toLocaleString('es-CL')}
                    </strong>
                  </span>
                  <button
                    type="button"
                    onClick={() => setForm((f) => ({ ...f, cost_price: calculatedInsumosCost.toString() }))}
                    className="text-xs font-medium text-[#e0b45a] hover:text-[#f2cf82] underline underline-offset-2 cursor-pointer"
                  >
                    Aplicar al costo
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <Field label="Stock actual" required>
              <input
                type="number"
                min="0"
                step="1"
                value={form.stock}
                onChange={(e) => setForm({ ...form, stock: e.target.value })}
                required
                className={`${inputClass} font-mono tabular-nums`}
              />
            </Field>
            <Field label="Alerta de stock mínimo" required>
              <input
                type="number"
                min="0"
                step="1"
                value={form.min_stock}
                onChange={(e) => setForm({ ...form, min_stock: e.target.value })}
                required
                className={`${inputClass} font-mono tabular-nums`}
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Precio costo (CLP)" required>
              <input
                type="number"
                min="0"
                step="1"
                value={form.cost_price}
                onChange={(e) => setForm({ ...form, cost_price: e.target.value })}
                required
                className={`${inputClass} font-mono tabular-nums`}
              />
            </Field>
            <Field label="Precio venta (CLP)" required={form.category === 'mercancia'}>
              <input
                type="number"
                min="0"
                step="1"
                value={form.sale_price}
                onChange={(e) => setForm({ ...form, sale_price: e.target.value })}
                required={form.category === 'mercancia'}
                className={`${inputClass} font-mono tabular-nums`}
              />
            </Field>
          </div>

          <Field label="Imagen del elemento">
            <div className="space-y-2.5">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={form.image_url}
                  onChange={(e) => setForm({ ...form, image_url: e.target.value })}
                  placeholder="Ruta de imagen o URL..."
                  className={`${inputClass} flex-1 font-mono`}
                />
                <input
                  type="file"
                  ref={fileInputRef}
                  onChange={handleFileChange}
                  className="hidden"
                  accept="image/*"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploading}
                  className="h-10 px-3.5 rounded-lg bg-[#0f1116] border border-white/[0.1] hover:border-white/[0.18] text-xs font-medium text-[#d6dbe3] hover:text-white inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer shrink-0 transition-colors"
                >
                  <Upload size={13} />
                  <span>{uploading ? 'Subiendo...' : 'Subir'}</span>
                </button>
              </div>

              {form.image_url && (
                <div className="relative w-full h-32 bg-[#0c0e12] border border-white/[0.08] rounded-xl overflow-hidden flex items-center justify-center p-2">
                  <img
                    src={
                      form.image_url.startsWith('http')
                        ? form.image_url
                        : `${api.defaults.baseURL}${form.image_url}`
                    }
                    alt="Vista previa"
                    className="object-contain max-h-full max-w-full rounded"
                  />
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, image_url: '' })}
                    className="absolute top-2 right-2 p-1.5 bg-black/75 hover:bg-black text-white rounded-full transition-colors cursor-pointer"
                    aria-label="Quitar imagen"
                  >
                    <X size={12} />
                  </button>
                </div>
              )}
            </div>
          </Field>

          {error && (
            <div className="bg-rose-500/10 border border-rose-500/30 rounded-lg px-3.5 py-2.5 text-rose-200 text-xs">
              {error}
            </div>
          )}

          <div className="flex gap-2.5 pt-2 border-t border-white/[0.08]">
            <button
              type="button"
              onClick={onClose}
              className="px-5 h-10 rounded-lg text-xs font-medium text-[#c7cdd8] bg-[#0f1116] hover:bg-white/[0.05] border border-white/[0.1] transition-colors cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={loading}
              className="flex-1 h-10 bg-[#e0b45a] hover:bg-[#ecc676] disabled:opacity-50 text-[#0b0c0f] font-semibold text-xs rounded-lg transition-colors cursor-pointer"
            >
              {loading ? 'Guardando...' : isEdit ? 'Guardar cambios' : 'Crear elemento'}
            </button>
          </div>
        </form>
      </motion.div>
    </motion.div>
  )
}
