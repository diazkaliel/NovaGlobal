import { useState } from 'react'
import { Package, Plus, Trash2 } from 'lucide-react'

/**
 * Selector reutilizable de insumos / prendas base para descontar stock atómicamente
 * al aprobar una orden o al crear una orden manual en Bravo.
 */
export default function BravoUsedItemsPicker({
  inventoryItems = [],
  value = [],
  onChange,
  compact = false,
}) {
  const [selectedId, setSelectedId] = useState('')
  const [qty, setQty] = useState('1')
  const [localError, setLocalError] = useState('')

  const availableItems = inventoryItems.filter((item) => Number(item.stock || 0) > 0)
  const selectedItem = availableItems.find((item) => String(item.id) === String(selectedId))

  const handleAdd = () => {
    setLocalError('')
    if (!selectedItem) {
      setLocalError('Selecciona un insumo o prenda del inventario.')
      return
    }
    const parsedQty = Math.trunc(Number(qty))
    if (!Number.isFinite(parsedQty) || parsedQty < 1) {
      setLocalError('Indica una cantidad válida (mínimo 1).')
      return
    }

    const existing = value.find((entry) => entry.item_id === selectedItem.id)
    const nextQty = (existing ? existing.quantity : 0) + parsedQty
    if (nextQty > Number(selectedItem.stock || 0)) {
      setLocalError(
        `Stock insuficiente para "${selectedItem.name}" (disponible: ${selectedItem.stock}).`
      )
      return
    }

    const updated = existing
      ? value.map((entry) =>
          entry.item_id === selectedItem.id ? { ...entry, quantity: nextQty } : entry
        )
      : [
          ...value,
          {
            item_id: selectedItem.id,
            name: selectedItem.name,
            category: selectedItem.category,
            stock: Number(selectedItem.stock || 0),
            quantity: parsedQty,
          },
        ]

    onChange(updated)
    setSelectedId('')
    setQty('1')
  }

  const handleRemove = (itemId) => {
    setLocalError('')
    onChange(value.filter((entry) => entry.item_id !== itemId))
  }

  return (
    <div className={compact ? 'space-y-2' : 'space-y-3'}>
      <div className="flex items-center justify-between gap-2">
        <label className="text-[11px] font-mono uppercase tracking-wider text-zinc-400 inline-flex items-center gap-1.5">
          <Package size={12} className="text-amber-400" />
          <span>Descontar insumos / prendas de stock (opcional)</span>
        </label>
        {value.length > 0 && (
          <span className="text-[10px] font-mono text-amber-300 font-bold">
            {value.length} asignado{value.length === 1 ? '' : 's'}
          </span>
        )}
      </div>

      <div className="flex flex-col sm:flex-row gap-2">
        <select
          value={selectedId}
          onChange={(e) => { setSelectedId(e.target.value); setLocalError('') }}
          className="flex-1 min-w-0 bg-zinc-950 border border-zinc-700 focus:border-amber-400 rounded-xl px-3 py-2 text-xs text-white focus:outline-none"
        >
          <option value="">
            {availableItems.length === 0
              ? 'Sin insumos con stock disponible'
              : 'Elegir insumo o prenda del stock...'}
          </option>
          {availableItems.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} ({item.category === 'insumo' ? 'Insumo' : 'Prenda'} · Stock: {item.stock})
            </option>
          ))}
        </select>

        <div className="flex items-center gap-2">
          <input
            type="number"
            min="1"
            max={selectedItem ? Number(selectedItem.stock) : 999}
            value={qty}
            onChange={(e) => { setQty(e.target.value); setLocalError('') }}
            aria-label="Cantidad a descontar"
            className="w-20 bg-zinc-950 border border-zinc-700 focus:border-amber-400 rounded-xl px-2.5 py-2 text-xs font-mono text-white text-center focus:outline-none"
          />
          <button
            type="button"
            onClick={handleAdd}
            disabled={!selectedId}
            className="px-3 py-2 rounded-xl bg-zinc-800 hover:bg-zinc-700 disabled:opacity-40 border border-zinc-700 text-zinc-100 text-xs font-bold inline-flex items-center gap-1 cursor-pointer transition-colors shrink-0"
          >
            <Plus size={13} />
            <span>Asignar</span>
          </button>
        </div>
      </div>

      {localError && (
        <p className="text-[11px] text-rose-300 font-medium">{localError}</p>
      )}

      {value.length > 0 && (
        <ul className="space-y-1.5">
          {value.map((entry) => (
            <li
              key={entry.item_id}
              className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-xl bg-zinc-950/80 border border-zinc-800 text-xs"
            >
              <div className="min-w-0 truncate">
                <span className="font-semibold text-zinc-100">{entry.name}</span>
                <span className="ml-2 font-mono text-amber-300 font-bold">× {entry.quantity}</span>
                <span className="ml-2 text-[10px] font-mono text-zinc-500">
                  (quedarán {Math.max(0, entry.stock - entry.quantity)})
                </span>
              </div>
              <button
                type="button"
                onClick={() => handleRemove(entry.item_id)}
                className="p-1 rounded-lg text-zinc-500 hover:text-rose-400 hover:bg-rose-950/40 cursor-pointer shrink-0"
                title="Quitar insumo"
              >
                <Trash2 size={13} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
