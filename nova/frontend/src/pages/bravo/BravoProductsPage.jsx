import { useState, useEffect, useCallback } from 'react'
import { AnimatePresence } from 'framer-motion'
import {
  Plus, Search, Package, AlertTriangle, TrendingUp, TrendingDown,
  Image as ImageIcon, Archive, Edit, AlertCircle, FileSpreadsheet,
  Upload, Wrench, ShoppingBag, DollarSign, Layers, X,
} from 'lucide-react'
import { loadAllPages } from '../../api/allPages'
import { useAuth } from '../../context/AuthContext'
import {
  getBravoInventoryItems as getInventoryItems,
  deleteBravoInventoryItem as archiveInventoryItem,
} from '../../api/bravo'
import BravoBackground from '../../components/bravo/BravoBackground'
import ProductFormModal from '../../components/bravo/products/ProductFormModal'
import ProductDetailModal from '../../components/bravo/products/ProductDetailModal'
import BulkUploadModal from '../../components/bravo/products/BulkUploadModal'
import api from '../../api/client'

export default function BravoProductsPage() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [activeTab, setActiveTab] = useState('insumo')
  const [showArchived, setShowArchived] = useState(false)
  const [showLowStock, setShowLowStock] = useState(false)
  const [actionError, setActionError] = useState('')

  const [modalItem, setModalItem] = useState(null)
  const [showModal, setShowModal] = useState(false)
  const [showBulkModal, setShowBulkModal] = useState(false)
  const [selectedDetailItem, setSelectedDetailItem] = useState(null)
  const [showDetailModal, setShowDetailModal] = useState(false)

  const fetchItems = useCallback(async () => {
    setLoading(true)
    setActionError('')
    try {
      const params = { limit: 200, archived: showArchived }
      if (showLowStock) params.low_stock = true
      const loaded = await loadAllPages(getInventoryItems, params, 200)
      setItems(loaded)
      if (loaded.length > 0) {
        setActiveTab((prev) => (loaded.some((i) => i.category === prev) ? prev : loaded[0].category))
      }
    } catch (err) {
      console.error(err)
      setActionError('No se pudo cargar el inventario de Bravo.')
    } finally {
      setLoading(false)
    }
  }, [showLowStock, showArchived])

  useEffect(() => {
    const timer = setTimeout(() => {
      fetchItems()
    }, 0)
    return () => clearTimeout(timer)
  }, [fetchItems])

  const handleArchive = async (id, name, e) => {
    e?.stopPropagation()
    if (
      window.confirm(
        `¿Archivar "${name}"? Sus datos quedarán disponibles en Archivados y sus consumos en las órdenes.`
      )
    ) {
      try {
        await archiveInventoryItem(id)
        fetchItems()
      } catch (err) {
        setActionError(err.response?.data?.detail || 'Error al archivar el elemento.')
      }
    }
  }

  const handleExport = async () => {
    setActionError('')
    try {
      const response = await api.get('/inventory/export/excel?system=bravo', {
        responseType: 'blob',
      })
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', 'Inventario_Bravo.xlsx')
      document.body.appendChild(link)
      link.click()
      link.parentNode.removeChild(link)
      window.URL.revokeObjectURL(url)
    } catch (err) {
      console.error('Error al exportar', err)
      setActionError('No se pudo exportar el inventario a Excel.')
    }
  }

  const filtered = items
    .filter((i) => i.category === activeTab)
    .filter((i) => i.name.toLowerCase().includes(search.toLowerCase()))

  const stats = {
    total: items.length,
    lowStock: items.filter((i) => i.stock <= i.min_stock).length,
    insumos: items.filter((i) => i.category === 'insumo').length,
    mercancia: items.filter((i) => i.category === 'mercancia').length,
    totalValue: items.reduce((sum, i) => sum + i.stock * Number(i.sale_price || 0), 0),
  }

  const kpiCards = [
    {
      label: 'Insumos de Taller',
      value: stats.insumos,
      sub: 'Materias primas y consumibles',
      icon: Wrench,
      accent: 'text-[#e0b45a]',
    },
    {
      label: 'Productos de Venta',
      value: stats.mercancia,
      sub: 'Catálogo comercial activo',
      icon: ShoppingBag,
      accent: 'text-emerald-400',
    },
    {
      label: 'Stock Crítico',
      value: stats.lowStock,
      sub: stats.lowStock > 0 ? 'Bajo el mínimo definido' : 'Niveles saludables',
      icon: AlertTriangle,
      accent: stats.lowStock > 0 ? 'text-rose-400' : 'text-[#8e95a2]',
      highlight: stats.lowStock > 0,
    },
    {
      label: 'Valor del Catálogo',
      value: `$${stats.totalValue.toLocaleString('es-CL')}`,
      sub: 'Stock valorizado a precio venta',
      icon: DollarSign,
      accent: 'text-[#f3f4f6]',
    },
  ]

  return (
    <div className="max-w-[1440px] mx-auto space-y-6 pb-16 text-left">
      <BravoBackground />

      {/* Encabezado ejecutivo */}
      <header className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-5 border-b border-white/[0.07]">
        <div className="space-y-1">
          <p className="text-xs text-[#949ba8] font-medium font-mono">
            {items.length} elementos {showArchived ? 'archivados' : 'activos'} · Personalizaciones Bravo
          </p>
          <h1 className="text-2xl md:text-[26px] font-bold text-[#f3f4f6] tracking-tight">
            Catálogo e Inventario
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start md:self-auto">
          <button
            type="button"
            onClick={() => setShowBulkModal(true)}
            className="h-9 px-3.5 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <Upload size={14} className="text-[#e0b45a]" />
            <span>Importar CSV / Excel</span>
          </button>

          <button
            type="button"
            onClick={handleExport}
            className="h-9 px-3.5 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <FileSpreadsheet size={14} className="text-emerald-400" />
            <span>Exportar Excel</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setModalItem(null)
              setShowModal(true)
            }}
            className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold inline-flex items-center gap-1.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.35)] transition-colors cursor-pointer"
          >
            <Plus size={15} strokeWidth={2.4} />
            <span>Nuevo Elemento</span>
          </button>
        </div>
      </header>

      {/* Aviso de error */}
      {actionError && (
        <div className="flex items-center justify-between gap-3 px-4 py-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-xs">
          <div className="flex items-center gap-2">
            <AlertTriangle size={14} className="text-rose-400 shrink-0" />
            <span>{actionError}</span>
          </div>
          <button
            type="button"
            onClick={() => setActionError('')}
            className="p-1 rounded-md hover:bg-white/10 text-rose-300 cursor-pointer"
            aria-label="Cerrar error"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* KPIs del catálogo */}
      {!showArchived && (
        <section aria-label="Resumen de inventario" className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
          {kpiCards.map((stat) => {
            const Icon = stat.icon
            return (
              <div
                key={stat.label}
                className={`rounded-xl border p-4 flex items-start justify-between gap-3 ${
                  stat.highlight
                    ? 'border-rose-500/35 bg-rose-500/[0.04]'
                    : 'border-white/[0.08] bg-[#14171d]'
                }`}
              >
                <div className="space-y-1 min-w-0">
                  <p className="text-xs text-[#949ba8] font-medium truncate">{stat.label}</p>
                  <p className={`text-xl font-bold font-mono tabular-nums tracking-tight ${stat.accent}`}>
                    {stat.value}
                  </p>
                  <p className="text-[11px] text-[#7c8492] truncate">{stat.sub}</p>
                </div>
                <div className="p-2 rounded-lg bg-white/[0.03] border border-white/[0.06] shrink-0">
                  <Icon size={16} className={stat.accent} />
                </div>
              </div>
            )
          })}
        </section>
      )}

      {/* Pestañas de categoría y barra de filtros */}
      <section className="flex flex-col lg:flex-row gap-3 items-stretch lg:items-center justify-between border-b border-white/[0.07] pb-4">
        <div className="inline-flex bg-[#0f1116] border border-white/[0.08] p-1 rounded-xl self-start">
          {[
            { id: 'insumo', label: 'Insumos de Taller', count: stats.insumos, icon: Wrench },
            { id: 'mercancia', label: 'Productos p/ Venta', count: stats.mercancia, icon: ShoppingBag },
          ].map((tab) => {
            const Icon = tab.icon
            const active = activeTab === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`h-8 px-3.5 rounded-lg text-xs font-medium inline-flex items-center gap-2 transition-colors cursor-pointer ${
                  active
                    ? 'bg-[#e0b45a] text-[#0b0c0f] font-semibold'
                    : 'text-[#949ba8] hover:text-white'
                }`}
              >
                <Icon size={13} />
                <span>{tab.label}</span>
                <span
                  className={`px-1.5 py-0.5 rounded text-[10px] font-mono tabular-nums ${
                    active ? 'bg-black/15 text-[#0b0c0f]' : 'bg-white/[0.06] text-[#c7cdd8]'
                  }`}
                >
                  {tab.count}
                </span>
              </button>
            )
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[220px] sm:w-64">
            <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6e7684]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={`Buscar en ${activeTab === 'insumo' ? 'insumos' : 'productos'}...`}
              className="w-full h-9 bg-[#0c0e12] border border-white/[0.09] hover:border-white/[0.16] focus:border-[#e0b45a]/65 rounded-lg pl-9 pr-8 text-xs text-[#f3f4f6] placeholder-[#646b78] transition-colors"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-[#7c8492] hover:text-white cursor-pointer"
                aria-label="Limpiar búsqueda"
              >
                <X size={13} />
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setShowLowStock((v) => !v)}
            className={`h-9 px-3 rounded-lg text-xs font-medium border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
              showLowStock
                ? 'bg-rose-500/12 border-rose-500/35 text-rose-300'
                : 'bg-[#14171d] border-white/[0.08] text-[#949ba8] hover:text-white hover:border-white/[0.15]'
            }`}
          >
            <AlertCircle size={13} />
            <span>Stock bajo</span>
          </button>

          <button
            type="button"
            onClick={() => setShowArchived((v) => !v)}
            className={`h-9 px-3 rounded-lg text-xs font-medium border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
              showArchived
                ? 'bg-[#e0b45a]/14 border-[#e0b45a]/40 text-[#f2cf82]'
                : 'bg-[#14171d] border-white/[0.08] text-[#949ba8] hover:text-white hover:border-white/[0.15]'
            }`}
          >
            <Archive size={13} />
            <span>Archivados</span>
          </button>
        </div>
      </section>

      {/* Grilla de elementos */}
      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div
              key={i}
              className="h-64 bg-[#14171d] border border-white/[0.07] rounded-xl opacity-60"
            />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="bg-[#14171d] border border-white/[0.08] rounded-xl py-16 text-center space-y-2">
          <Package size={32} className="mx-auto text-[#646b78]" />
          <p className="text-sm font-medium text-[#d6dbe3]">No se encontraron elementos registrados</p>
          {!showArchived && (
            <p className="text-xs text-[#7c8492]">
              Crea un nuevo elemento o importa tu catálogo desde Excel/CSV.
            </p>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((item) => {
            const isLow = item.stock <= item.min_stock
            const isMercancia = item.category === 'mercancia'
            const profit = Number(item.sale_price) - Number(item.cost_price)
            const margin = Number(item.cost_price) > 0 ? (profit / Number(item.cost_price)) * 100 : 0

            return (
              <article
                key={item.id}
                onClick={() => {
                  setSelectedDetailItem(item)
                  setShowDetailModal(true)
                }}
                className={`group bg-[#14171d] hover:bg-[#191d25] border rounded-xl overflow-hidden flex flex-col justify-between transition-colors cursor-pointer ${
                  isLow
                    ? 'border-rose-500/35 hover:border-rose-400/55'
                    : 'border-white/[0.08] hover:border-white/[0.18]'
                }`}
              >
                {/* Imagen y etiqueta de stock */}
                <div className="h-44 bg-[#0c0e12] relative flex items-center justify-center border-b border-white/[0.07] overflow-hidden">
                  {item.image_url ? (
                    <img
                      src={
                        item.image_url.startsWith('http')
                          ? item.image_url
                          : `${api.defaults.baseURL}${item.image_url}`
                      }
                      alt={item.name}
                      className="w-full h-full object-contain p-3 transition-transform duration-200 group-hover:scale-[1.03]"
                      onError={(e) => {
                        e.target.onerror = null
                        e.target.style.display = 'none'
                      }}
                    />
                  ) : (
                    <div className="flex flex-col items-center gap-1.5 text-[#646b78]">
                      <ImageIcon size={28} />
                      <span className="text-[11px] font-mono">Sin imagen</span>
                    </div>
                  )}

                  <div className="absolute top-3 right-3">
                    <span
                      className={`px-2.5 py-1 rounded-md text-[11px] font-mono tabular-nums font-medium border ${
                        isLow
                          ? 'bg-rose-950/90 border-rose-500/40 text-rose-300'
                          : 'bg-[#0b0c0f]/85 border-white/[0.1] text-[#d6dbe3]'
                      }`}
                    >
                      {isMercancia
                        ? `Stock: ${item.stock}`
                        : `Stock: ${item.stock} / Mín: ${item.min_stock}`}
                    </span>
                  </div>
                </div>

                {/* Cuerpo */}
                <div className="p-4 flex-1 flex flex-col justify-between space-y-4">
                  <div className="space-y-1.5">
                    <h3 className="text-[13px] font-semibold text-[#f3f4f6] truncate" title={item.name}>
                      {item.name}
                    </h3>

                    {isMercancia ? (
                      <div className="flex items-center justify-between text-xs text-[#949ba8] font-mono tabular-nums">
                        <span>Costo: ${Number(item.cost_price).toLocaleString('es-CL')}</span>
                        <span
                          className={`inline-flex items-center gap-1 ${
                            margin >= 0 ? 'text-emerald-400' : 'text-rose-400'
                          }`}
                        >
                          {margin >= 0 ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
                          {margin.toFixed(0)}%
                        </span>
                      </div>
                    ) : (
                      <div className="flex items-center justify-between text-xs text-[#949ba8] font-mono tabular-nums">
                        <span>Insumo de taller</span>
                        <span>Costo: ${Number(item.cost_price).toLocaleString('es-CL')}</span>
                      </div>
                    )}

                    {item.recipe_items && item.recipe_items.length > 0 && (
                      <div className="pt-1">
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-[#e0b45a]/10 border border-[#e0b45a]/25 text-[#f2cf82] text-[11px] font-mono">
                          <Layers size={11} />
                          {item.recipe_items.length}{' '}
                          {item.recipe_items.length === 1 ? 'insumo vinculado' : 'insumos vinculados'}
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Pie de tarjeta */}
                  <div className="flex items-center justify-between pt-3 border-t border-white/[0.06]">
                    <div>
                      {isMercancia ? (
                        <>
                          <p className="text-[11px] text-[#7c8492]">Precio venta</p>
                          <p className="text-base font-bold text-[#e0b45a] font-mono tabular-nums">
                            ${Number(item.sale_price).toLocaleString('es-CL')}
                          </p>
                        </>
                      ) : (
                        <>
                          <p className="text-[11px] text-[#7c8492]">Valor en stock</p>
                          <p className="text-sm font-semibold text-[#f3f4f6] font-mono tabular-nums">
                            ${(item.stock * Number(item.cost_price || 0)).toLocaleString('es-CL')}
                          </p>
                        </>
                      )}
                    </div>

                    {item.archived_at ? (
                      <span className="text-[11px] text-[#7c8492] font-mono">
                        Archivado {new Date(item.archived_at).toLocaleDateString('es-CL')}
                      </span>
                    ) : (
                      <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            setModalItem(item)
                            setShowModal(true)
                          }}
                          className="p-2 rounded-lg border border-white/[0.09] bg-[#0f1116] text-[#949ba8] hover:text-white hover:border-white/[0.18] transition-colors cursor-pointer"
                          title="Editar elemento"
                          aria-label={`Editar ${item.name}`}
                        >
                          <Edit size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => handleArchive(item.id, item.name, e)}
                          disabled={!isAdmin}
                          className="p-2 rounded-lg border border-white/[0.09] bg-[#0f1116] text-[#949ba8] hover:text-rose-300 hover:border-rose-500/35 hover:bg-rose-500/10 disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                          title={isAdmin ? 'Archivar elemento' : 'Solo administradores pueden archivar'}
                          aria-label={`Archivar ${item.name}`}
                        >
                          <Archive size={13} />
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}

      {/* Modales */}
      <AnimatePresence>
        {showModal && (
          <ProductFormModal
            item={modalItem}
            defaultCategory={activeTab === 'mercancia' ? 'mercancia' : 'insumo'}
            availableInsumos={items.filter((i) => i.category === 'insumo')}
            onClose={() => {
              setShowModal(false)
              setModalItem(null)
            }}
            onUpdated={() => {
              setShowModal(false)
              setModalItem(null)
              fetchItems()
            }}
          />
        )}
      </AnimatePresence>

      <AnimatePresence>
        {showDetailModal && (
          <ProductDetailModal
            item={selectedDetailItem}
            onClose={() => {
              setShowDetailModal(false)
              setSelectedDetailItem(null)
            }}
            onEdit={(it) => {
              setModalItem(it)
              setShowModal(true)
            }}
          />
        )}
      </AnimatePresence>

      <AnimatePresence>
        {showBulkModal && (
          <BulkUploadModal onClose={() => setShowBulkModal(false)} onSuccess={fetchItems} />
        )}
      </AnimatePresence>
    </div>
  )
}
