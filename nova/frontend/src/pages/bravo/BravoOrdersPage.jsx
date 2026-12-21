import { useState, useEffect, useRef, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Plus, Search, ChevronRight, ChevronLeft, Calendar, ChevronDown,
  Trash2, Grid, List, CheckCircle2, DollarSign, X, RefreshCw,
  Image as ImageIcon, AlertTriangle, ShieldCheck, Layers,
  ClipboardCheck, Clock, Package, User, Flame,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import {
  getBravoOrders as getRepairs,
  getBravoOrderCounts,
  updateBravoOrderStatus as updateRepairStatus,
  deleteBravoOrder as deleteRepair,
} from '../../api/bravo'
import { createQAInspection } from '../../api/bravoBlueprint'
import api from '../../api/client'
import BravoBackground from '../../components/bravo/BravoBackground'
import WhatsAppButton from '../../components/WhatsAppButton'
import { STATUS_CONFIG_BRAVO, STAGES_SEQUENCE, StatusBadge } from '../../utils/bravoStatusConfig'

const ALL_STATUSES = Object.keys(STATUS_CONFIG_BRAVO)

function sanitizeClpInput(raw) {
  return String(raw || '').replace(/[^\d]/g, '')
}

function StatusDropdown({ repair, onUpdate }) {
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [menuPosition, setMenuPosition] = useState('bottom')
  const [menuStyle, setMenuStyle] = useState({})
  const ref = useRef(null)

  const handleChange = async (newStatus) => {
    if (newStatus === repair.status) {
      setOpen(false)
      return
    }
    setLoading(true)
    setOpen(false)
    try {
      await onUpdate(repair.id, newStatus)
    } finally {
      setLoading(false)
    }
  }

  const handleToggle = (e) => {
    e.preventDefault()
    e.stopPropagation()
    if (!open && ref.current) {
      const rect = ref.current.getBoundingClientRect()
      const spaceBelow = window.innerHeight - rect.bottom
      const position = spaceBelow < 280 ? 'top' : 'bottom'
      const style = {
        position: 'fixed',
        zIndex: 99999,
        right: `${Math.max(12, window.innerWidth - rect.right)}px`,
        left: 'auto',
      }
      if (position === 'top') {
        style.bottom = `${window.innerHeight - rect.top + 6}px`
        style.top = 'auto'
      } else {
        style.top = `${rect.bottom + 6}px`
        style.bottom = 'auto'
      }
      setMenuPosition(position)
      setMenuStyle(style)
    }
    setOpen((o) => !o)
  }

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={handleToggle}
        disabled={loading}
        className="flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-medium bg-[#14171d] border border-white/[0.09] text-[#d6dbe3] hover:text-white hover:border-white/[0.18] disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
      >
        {loading ? (
          <span className="text-[#949ba8]">Actualizando…</span>
        ) : (
          <>
            <span>Estado</span>
            <ChevronDown
              size={12}
              className={`transition-transform duration-150 ${open ? 'rotate-180 text-[#e0b45a]' : 'text-[#7c8492]'}`}
            />
          </>
        )}
      </button>

      {createPortal(
        <AnimatePresence>
          {open && (
            <>
              <div
                className="fixed inset-0 z-[99998]"
                onClick={(e) => {
                  e.stopPropagation()
                  setOpen(false)
                }}
              />
              <motion.ul
                role="listbox"
                initial={{ opacity: 0, y: menuPosition === 'top' ? 4 : -4, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: menuPosition === 'top' ? 4 : -4, scale: 0.98 }}
                transition={{ duration: 0.12 }}
                className="bg-[#14171d] border border-white/[0.12] rounded-xl p-1.5 min-w-[210px] shadow-[0_16px_40px_rgba(0,0,0,0.55)] list-none fixed z-[99999]"
                style={menuStyle}
              >
                {ALL_STATUSES.map((s) => {
                  const cfg = STATUS_CONFIG_BRAVO[s]
                  const active = s === repair.status
                  return (
                    <li
                      key={s}
                      role="option"
                      aria-selected={active}
                      onClick={(e) => {
                        e.stopPropagation()
                        handleChange(s)
                      }}
                      className={`flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-xs transition-colors cursor-pointer ${
                        active
                          ? 'bg-[#e0b45a]/12 text-[#f9e6ba] font-semibold'
                          : 'text-[#b6bcc8] hover:bg-white/[0.05] hover:text-white'
                      }`}
                    >
                      <span
                        className="w-2 h-2 rounded-full shrink-0"
                        style={{ background: cfg.dot }}
                      />
                      <span className="flex-1 text-left">{cfg.label}</span>
                      {active && (
                        <span className="text-[10px] text-[#e0b45a] font-mono">actual</span>
                      )}
                    </li>
                  )
                })}
              </motion.ul>
            </>
          )}
        </AnimatePresence>,
        document.body
      )}
    </div>
  )
}

export default function BravoOrdersPage() {
  const navigate = useNavigate()
  const [repairs, setRepairs] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [page, setPage] = useState(0)
  const [counts, setCounts] = useState({ by_status: {}, total: 0, overdue: 0 })
  const [viewMode, setViewMode] = useState('grid')
  const [actionError, setActionError] = useState('')

  // Modal de cobro al entregar
  const [showPaymentModal, setShowPaymentModal] = useState(false)
  const [selectedRepairForDelivery, setSelectedRepairForDelivery] = useState(null)
  const [paymentAmount, setPaymentAmount] = useState('')
  const [paymentMethod, setPaymentMethod] = useState('efectivo')
  const [deliveringStatus, setDeliveringStatus] = useState(false)

  // Modal de control de calidad (QA)
  const [showQAModal, setShowQAModal] = useState(false)
  const [qaTargetOrderId, setQaTargetOrderId] = useState(null)
  const [qaChecklist, setQaChecklist] = useState({
    hilos_cortados: false,
    sin_manchas: false,
    curado_temperatura: false,
    empaque_correcto: false,
  })
  const [qaComments, setQaComments] = useState('')

  const fetchRepairs = useCallback(async () => {
    setLoading(true)
    setActionError('')
    try {
      const params = { skip: page * 20, limit: 20 }
      if (statusFilter) params.status = statusFilter
      if (search.trim()) params.search = search.trim()
      const [ordersResponse, countsResponse] = await Promise.all([
        getRepairs(params),
        getBravoOrderCounts(),
      ])
      setRepairs(ordersResponse.data || [])
      setCounts(countsResponse.data || { by_status: {}, total: 0, overdue: 0 })
    } catch (err) {
      console.error(err)
      setActionError('No se pudieron cargar las órdenes. Intenta refrescar.')
    } finally {
      setLoading(false)
    }
  }, [page, statusFilter, search])

  useEffect(() => {
    const timeout = setTimeout(fetchRepairs, search.trim() ? 250 : 0)
    return () => clearTimeout(timeout)
  }, [fetchRepairs, search])

  const handleDeleteRepair = async (repairId, orderNumber, e) => {
    e.stopPropagation()
    if (
      window.confirm(
        `¿Estás seguro de que deseas eliminar la orden Bravo ${orderNumber}? Si tenía insumos descontados, se restaurarán al stock.`
      )
    ) {
      try {
        await deleteRepair(repairId)
        fetchRepairs()
      } catch (err) {
        setActionError(err.response?.data?.detail || 'Error al eliminar la orden.')
      }
    }
  }

  const handleStepStatus = async (repairId, currentStatus, direction) => {
    let currentIndex = STAGES_SEQUENCE.indexOf(currentStatus)
    if (currentIndex === -1) currentIndex = 0

    const nextIndex = direction === 'next' ? currentIndex + 1 : currentIndex - 1
    if (nextIndex < 0 || nextIndex >= STAGES_SEQUENCE.length) return

    await handleStatusUpdate(repairId, STAGES_SEQUENCE[nextIndex])
  }

  const handleStatusUpdate = async (repairId, newStatus) => {
    setActionError('')
    if (newStatus === 'entregado') {
      const rep = repairs.find((r) => r.id === repairId)
      if (rep) {
        setSelectedRepairForDelivery(rep)
        const cost = parseFloat(rep.repair_cost || 0)
        const dep = parseFloat(rep.deposit || 0)
        setPaymentAmount(String(Math.max(0, Math.round(cost - dep))))
        setPaymentMethod('efectivo')
        setShowPaymentModal(true)
      }
      return
    }

    const previousRepairs = [...repairs]
    setRepairs((prev) => prev.map((r) => (r.id === repairId ? { ...r, status: newStatus } : r)))

    try {
      await updateRepairStatus(repairId, newStatus)
      await fetchRepairs()
    } catch (err) {
      setRepairs(previousRepairs)
      if (err.response?.status === 422) {
        setQaTargetOrderId(repairId)
        setQaChecklist({
          hilos_cortados: false,
          sin_manchas: false,
          curado_temperatura: false,
          empaque_correcto: false,
        })
        setQaComments('')
        setShowQAModal(true)
      } else {
        setActionError(err.response?.data?.detail || 'Error al actualizar el estado.')
      }
    }
  }

  const handleDeliverConfirm = async () => {
    if (!selectedRepairForDelivery) return
    setDeliveringStatus(true)
    setActionError('')
    const targetId = selectedRepairForDelivery.id
    const previousRepairs = [...repairs]

    setRepairs((prev) => prev.map((r) => (r.id === targetId ? { ...r, status: 'entregado' } : r)))
    setShowPaymentModal(false)
    setSelectedRepairForDelivery(null)

    try {
      await updateRepairStatus(targetId, {
        new_status: 'entregado',
        payment_amount: parseFloat(paymentAmount || 0),
        payment_method: paymentMethod,
      })
      await fetchRepairs()
    } catch (err) {
      setRepairs(previousRepairs)
      setActionError(err.response?.data?.detail || 'Error al entregar la orden.')
    } finally {
      setDeliveringStatus(false)
    }
  }

  const handleSubmitQA = async (e) => {
    e.preventDefault()
    if (!qaTargetOrderId) return
    const passed = Object.values(qaChecklist).every((val) => val === true)
    if (!passed) {
      setActionError('Debes marcar todos los puntos de inspección para pasar la orden a Listo.')
      return
    }
    try {
      await createQAInspection({
        order_id: qaTargetOrderId,
        checklist_results: qaChecklist,
        passed: true,
        comments: qaComments,
      })
      await updateRepairStatus(qaTargetOrderId, { new_status: 'listo' })
      setRepairs((prev) => prev.map((r) => (r.id === qaTargetOrderId ? { ...r, status: 'listo' } : r)))
      setShowQAModal(false)
      setQaTargetOrderId(null)
      fetchRepairs()
    } catch (err) {
      console.error(err)
      setActionError('Error al guardar el control de calidad.')
    }
  }

  const filtered = repairs
  const getStatusCount = (st) => counts.by_status?.[st] ?? repairs.filter((r) => r.status === st).length

  const pendingCount = counts.by_status?.pendiente || 0
  const activeCount =
    (counts.total || 0) - (counts.by_status?.entregado || 0) - (counts.by_status?.cancelado || 0)
  const readyCount = counts.by_status?.listo || 0
  const overdueCount = counts.overdue || 0

  const kpis = [
    {
      label: 'Proyectos Activos',
      value: Math.max(0, activeCount),
      sub: 'En diseño o producción',
      icon: Layers,
      accent: 'text-[#e0b45a]',
      active: statusFilter === '',
      onClick: () => {
        setStatusFilter('')
        setPage(0)
      },
    },
    {
      label: 'Por Aprobar',
      value: pendingCount,
      sub: pendingCount > 0 ? 'Pendientes de cotización' : 'Bandeja al día',
      icon: ClipboardCheck,
      accent: pendingCount > 0 ? 'text-amber-300' : 'text-[#8e95a2]',
      highlight: pendingCount > 0 ? 'amber' : false,
      active: statusFilter === 'pendiente',
      onClick: () => {
        setStatusFilter(statusFilter === 'pendiente' ? '' : 'pendiente')
        setPage(0)
      },
    },
    {
      label: 'Listas p/ Entrega',
      value: readyCount,
      sub: 'Esperando retiro en mesón',
      icon: CheckCircle2,
      accent: 'text-emerald-400',
      active: statusFilter === 'listo',
      onClick: () => {
        setStatusFilter(statusFilter === 'listo' ? '' : 'listo')
        setPage(0)
      },
    },
    {
      label: 'Entregas Atrasadas',
      value: overdueCount,
      sub: overdueCount > 0 ? 'Requieren seguimiento' : 'Fechas al día',
      icon: overdueCount > 0 ? AlertTriangle : Clock,
      accent: overdueCount > 0 ? 'text-rose-400' : 'text-[#8e95a2]',
      highlight: overdueCount > 0 ? 'rose' : false,
      active: false,
      onClick: () => {
        setStatusFilter('')
        setPage(0)
      },
    },
  ]

  const todayStart = new Date()
  todayStart.setHours(0, 0, 0, 0)

  return (
    <div className="max-w-[1440px] mx-auto space-y-6 pb-16 text-left">
      <BravoBackground />

      {/* Encabezado ejecutivo */}
      <header className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-white/[0.07]">
        <div className="space-y-1">
          <p className="text-xs text-[#949ba8] font-medium">Personalizaciones Bravo · Historial y seguimiento</p>
          <h1 className="text-2xl md:text-[26px] font-bold text-[#f3f4f6] tracking-tight">
            Órdenes de Trabajo
          </h1>
        </div>

        <div className="flex items-center gap-2.5 self-start sm:self-auto">
          {pendingCount > 0 && (
            <button
              type="button"
              onClick={() => navigate('/bravo/approvals')}
              className="h-9 px-3.5 rounded-lg bg-[#e0b45a]/10 hover:bg-[#e0b45a]/15 border border-[#e0b45a]/30 text-[#f2cf82] text-xs font-medium inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <ClipboardCheck size={14} />
              <span>Aprobar ({pendingCount})</span>
            </button>
          )}

          <button
            type="button"
            onClick={fetchRepairs}
            title="Refrescar órdenes"
            aria-label="Refrescar órdenes"
            className="h-9 w-9 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-white/[0.09] text-[#949ba8] hover:text-white inline-flex items-center justify-center transition-colors cursor-pointer"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin text-[#e0b45a]' : ''} />
          </button>

          <button
            type="button"
            onClick={() => navigate('/bravo/orders/new')}
            className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold inline-flex items-center gap-1.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.35)] transition-colors cursor-pointer"
          >
            <Plus size={15} strokeWidth={2.4} />
            <span>Nueva Orden</span>
          </button>
        </div>
      </header>

      {/* Banner de error operativo */}
      <AnimatePresence>
        {actionError && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="flex items-center justify-between gap-3 px-4 py-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-xs"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle size={14} className="text-rose-400 shrink-0" />
              <span>{actionError}</span>
            </div>
            <button
              type="button"
              onClick={() => setActionError('')}
              className="p-1 rounded-md hover:bg-white/10 text-rose-300 cursor-pointer"
              aria-label="Cerrar aviso"
            >
              <X size={14} />
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      {/* KPIs operativos */}
      <section aria-label="Resumen de órdenes" className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {kpis.map((stat) => {
          const Icon = stat.icon
          const surfaceStyle = stat.active
            ? 'border-[#e0b45a]/45 bg-[#191d25]'
            : stat.highlight === 'rose'
              ? 'border-rose-500/35 bg-rose-500/[0.04]'
              : stat.highlight === 'amber'
                ? 'border-[#e0b45a]/30 bg-[#e0b45a]/[0.04] hover:border-[#e0b45a]/50'
                : 'border-white/[0.08] bg-[#14171d] hover:border-white/[0.15]'

          return (
            <button
              key={stat.label}
              type="button"
              onClick={stat.onClick}
              className={`text-left rounded-xl border p-4 transition-colors cursor-pointer flex items-start justify-between gap-3 ${surfaceStyle}`}
            >
              <div className="space-y-1 min-w-0">
                <p className="text-xs text-[#949ba8] font-medium truncate">{stat.label}</p>
                <p className={`text-2xl font-bold font-mono tabular-nums tracking-tight ${stat.accent}`}>
                  {stat.value}
                </p>
                <p className="text-[11px] text-[#7c8492] truncate">{stat.sub}</p>
              </div>
              <div className="p-2 rounded-lg bg-white/[0.03] border border-white/[0.06] shrink-0">
                <Icon size={16} className={stat.accent} />
              </div>
            </button>
          )
        })}
      </section>

      {/* Barra de búsqueda, vista y filtros de estado */}
      <section className="space-y-3">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
          <div className="relative flex-1">
            <Search size={15} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6e7684]" />
            <input
              className="w-full h-10 bg-[#0c0e12] border border-white/[0.09] hover:border-white/[0.16] focus:border-[#e0b45a]/65 rounded-xl pl-10 pr-9 text-xs text-[#f3f4f6] placeholder-[#646b78] transition-colors"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(0)
              }}
              placeholder="Buscar por n° orden (BRV-...), cliente, prenda o diseño..."
            />
            {search && (
              <button
                type="button"
                onClick={() => {
                  setSearch('')
                  setPage(0)
                }}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[#7c8492] hover:text-white rounded-md cursor-pointer"
                aria-label="Limpiar búsqueda"
              >
                <X size={14} />
              </button>
            )}
          </div>

          <div className="inline-flex bg-[#0f1116] border border-white/[0.08] rounded-xl p-1 shrink-0 self-start sm:self-auto">
            <button
              type="button"
              onClick={() => setViewMode('grid')}
              className={`h-8 px-3 rounded-lg transition-colors inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer ${
                viewMode === 'grid'
                  ? 'bg-[#e0b45a] text-[#0b0c0f] font-semibold'
                  : 'text-[#949ba8] hover:text-white'
              }`}
            >
              <Grid size={13} />
              <span>Tarjetas</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode('list')}
              className={`h-8 px-3 rounded-lg transition-colors inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer ${
                viewMode === 'list'
                  ? 'bg-[#e0b45a] text-[#0b0c0f] font-semibold'
                  : 'text-[#949ba8] hover:text-white'
              }`}
            >
              <List size={13} />
              <span>Tabla</span>
            </button>
          </div>
        </div>

        {/* Filtros por estado */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setStatusFilter('')
              setPage(0)
            }}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors cursor-pointer ${
              statusFilter === ''
                ? 'bg-[#e0b45a]/15 border-[#e0b45a]/45 text-[#f9e6ba] font-semibold'
                : 'bg-[#14171d] border-white/[0.08] text-[#949ba8] hover:text-white hover:border-white/[0.15]'
            }`}
          >
            Todas <span className="font-mono text-[11px] opacity-80 ml-1">{counts.total || repairs.length}</span>
          </button>

          {ALL_STATUSES.map((s) => {
            const active = statusFilter === s
            const cfg = STATUS_CONFIG_BRAVO[s]
            const count = getStatusCount(s)
            return (
              <button
                key={s}
                type="button"
                onClick={() => {
                  setStatusFilter(active ? '' : s)
                  setPage(0)
                }}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors cursor-pointer inline-flex items-center gap-2 ${
                  active
                    ? 'bg-[#e0b45a]/15 border-[#e0b45a]/45 text-[#f9e6ba] font-semibold'
                    : 'bg-[#14171d] border-white/[0.08] text-[#949ba8] hover:text-white hover:border-white/[0.15]'
                }`}
              >
                <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: cfg.dot }} />
                <span>{cfg.label}</span>
                {count > 0 && (
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-mono tabular-nums ${
                      s === 'pendiente'
                        ? 'bg-[#e0b45a]/20 text-[#f2cf82] font-semibold'
                        : 'bg-white/[0.06] text-[#c7cdd8]'
                    }`}
                  >
                    {count}
                  </span>
                )}
              </button>
            )
          })}
        </div>
      </section>

      {/* Contenido principal: Tarjetas o Tabla */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div
              key={i}
              className="h-56 w-full bg-[#14171d] border border-white/[0.07] rounded-xl opacity-60"
            />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-16 bg-[#14171d] border border-white/[0.08] rounded-xl space-y-2">
          <Package size={32} className="mx-auto text-[#646b78]" />
          <p className="text-sm font-medium text-[#d6dbe3]">No se encontraron órdenes con estos filtros</p>
          <p className="text-xs text-[#7c8492]">Prueba limpiando la búsqueda o seleccionando otro estado.</p>
        </div>
      ) : viewMode === 'grid' ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((repair) => {
            const isCrit = repair.status === 'critico'
            const cost = parseFloat(repair.repair_cost || 0)
            const deposit = parseFloat(repair.deposit || 0)
            const balance = Math.max(0, cost - deposit)
            const percentPaid = cost > 0 ? Math.min(100, Math.round((deposit / cost) * 100)) : 0
            const fullyPaid = cost > 0 && balance <= 0
            const itemsCount = repair.items?.length || 0

            let isOverdue = false
            if (repair.estimated_delivery && repair.status !== 'entregado' && repair.status !== 'cancelado') {
              isOverdue = new Date(`${repair.estimated_delivery}T00:00:00`) < todayStart
            }

            const previewUrl = repair.mockup_file_url || repair.design_file_url

            return (
              <article
                key={repair.id}
                onClick={() => navigate(`/bravo/orders/${repair.id}`)}
                className={`group relative bg-[#14171d] border rounded-xl p-4 flex flex-col justify-between overflow-hidden cursor-pointer transition-all duration-150 hover:bg-[#191d25] ${
                  isCrit
                    ? 'border-rose-500/45'
                    : isOverdue
                      ? 'border-rose-500/30 hover:border-rose-400/50'
                      : 'border-white/[0.08] hover:border-white/[0.18]'
                }`}
              >
                {/* Franja de estado sutil a la izquierda */}
                <span
                  aria-hidden="true"
                  className="absolute left-0 top-0 bottom-0 w-[3px]"
                  style={{ background: STATUS_CONFIG_BRAVO[repair.status]?.dot || '#e0b45a' }}
                />

                <div className="space-y-3 pl-1">
                  {/* Cabecera: N° Orden + Estado */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-mono text-xs font-semibold text-[#e0b45a] tabular-nums">
                          {repair.order_number}
                        </span>
                        {repair.is_split_child && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-500/12 border border-amber-400/25 text-amber-300 text-[10px] font-medium">
                            Parcial
                          </span>
                        )}
                        {isCrit && (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 text-[10px] font-medium">
                            <Flame size={10} /> Prioritario
                          </span>
                        )}
                      </div>
                      <span className="text-[11px] text-[#7c8492] font-mono block mt-0.5">
                        {new Date(repair.created_at).toLocaleDateString('es-CL', {
                          day: '2-digit',
                          month: 'short',
                          year: 'numeric',
                        })}
                      </span>
                    </div>

                    <StatusBadge status={repair.status} />
                  </div>

                  {/* Miniatura de diseño/mockup si existe */}
                  {previewUrl && (
                    <div className="w-full h-24 rounded-lg overflow-hidden border border-white/[0.07] bg-[#0c0e12] relative">
                      <img
                        src={previewUrl.startsWith('http') ? previewUrl : `${api.defaults.baseURL}${previewUrl}`}
                        alt={`Diseño orden ${repair.order_number}`}
                        className="w-full h-full object-cover opacity-90 group-hover:opacity-100 transition-opacity"
                      />
                      <div className="absolute top-2 right-2 bg-[#0b0c0f]/80 px-1.5 py-0.5 rounded-md border border-white/[0.1] inline-flex items-center gap-1 text-[10px] text-[#d6dbe3] font-mono">
                        <ImageIcon size={10} className="text-[#e0b45a]" />
                        {repair.mockup_file_url ? 'Mockup' : 'Arte'}
                      </div>
                    </div>
                  )}

                  {/* Producto y cliente */}
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-[13px] font-semibold text-[#f3f4f6] capitalize truncate">
                        {repair.model || `${repair.device_type || 'Pedido'} ${repair.brand || ''}`.trim()}
                      </h3>
                      {itemsCount > 1 && (
                        <span className="px-1.5 py-0.5 rounded bg-white/[0.06] border border-white/[0.08] text-[10px] font-mono text-[#c7cdd8] shrink-0">
                          {itemsCount} ítems
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-[#949ba8] truncate flex items-center gap-1.5">
                      <User size={12} className="text-[#6e7684] shrink-0" />
                      <span className="truncate">{repair.client?.name || 'Cliente sin nombre'}</span>
                    </p>
                  </div>

                  {/* Técnica y ubicación */}
                  {(repair.print_technique || repair.print_location) && (
                    <div className="flex flex-wrap gap-1.5">
                      {repair.print_technique && (
                        <span className="px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[11px] font-mono text-[#d6dbe3] uppercase">
                          {repair.print_technique.replace(/_/g, ' ')}
                        </span>
                      )}
                      {repair.print_location && (
                        <span className="px-2 py-0.5 rounded-md bg-white/[0.03] border border-white/[0.07] text-[11px] text-[#949ba8]">
                          {repair.print_location}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Finanzas y entrega */}
                  <div className="pt-3 border-t border-white/[0.06] space-y-2">
                    <div className="flex items-center justify-between text-xs font-mono tabular-nums">
                      <span className="text-[#949ba8]">
                        Total <strong className="text-[#f3f4f6] font-semibold">${cost.toLocaleString('es-CL')}</strong>
                      </span>
                      <span
                        className={
                          fullyPaid
                            ? 'text-emerald-400 font-medium text-[11px]'
                            : cost === 0
                              ? 'text-[#7c8492] text-[11px]'
                              : 'text-[#e0b45a] font-medium text-[11px]'
                        }
                      >
                        {fullyPaid
                          ? 'Pagado'
                          : cost === 0
                            ? 'Sin cotizar'
                            : `$${balance.toLocaleString('es-CL')} pend.`}
                      </span>
                    </div>

                    <div className="w-full h-1 bg-white/[0.06] rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${
                          fullyPaid ? 'bg-emerald-500' : 'bg-[#e0b45a]'
                        }`}
                        style={{ width: `${percentPaid}%` }}
                      />
                    </div>

                    <div className="flex items-center justify-between text-[11px] font-mono">
                      <span className="text-[#7c8492]">Entrega</span>
                      {repair.estimated_delivery ? (
                        <span
                          className={`inline-flex items-center gap-1 ${
                            isOverdue ? 'text-rose-400 font-semibold' : 'text-[#c7cdd8]'
                          }`}
                        >
                          {isOverdue ? <AlertTriangle size={11} /> : <Calendar size={11} />}
                          {new Date(`${repair.estimated_delivery}T00:00:00`).toLocaleDateString('es-CL', {
                            day: '2-digit',
                            month: 'short',
                          })}
                        </span>
                      ) : (
                        <span className="text-[#646b78]">Sin fecha</span>
                      )}
                    </div>
                  </div>
                </div>

                {/* Pie de acciones */}
                <div className="flex items-center justify-between gap-2 mt-3.5 pt-3 border-t border-white/[0.06] pl-1">
                  <div
                    className="flex items-center gap-1 bg-[#0f1116] p-1 border border-white/[0.07] rounded-lg"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <button
                      type="button"
                      onClick={() => handleStepStatus(repair.id, repair.status, 'prev')}
                      disabled={STAGES_SEQUENCE.indexOf(repair.status) <= 0}
                      className="p-1 hover:bg-white/[0.06] rounded text-[#949ba8] hover:text-white disabled:opacity-25 disabled:cursor-not-allowed transition-colors cursor-pointer"
                      title="Retroceder estado"
                      aria-label="Retroceder estado"
                    >
                      <ChevronLeft size={14} />
                    </button>

                    <StatusDropdown repair={repair} onUpdate={handleStatusUpdate} />

                    <button
                      type="button"
                      onClick={() => handleStepStatus(repair.id, repair.status, 'next')}
                      disabled={
                        STAGES_SEQUENCE.indexOf(repair.status) === -1 ||
                        STAGES_SEQUENCE.indexOf(repair.status) >= STAGES_SEQUENCE.length - 1
                      }
                      className="p-1 hover:bg-white/[0.06] rounded text-[#949ba8] hover:text-white disabled:opacity-25 disabled:cursor-not-allowed transition-colors cursor-pointer"
                      title="Avanzar estado"
                      aria-label="Avanzar estado"
                    >
                      <ChevronRight size={14} />
                    </button>
                  </div>

                  <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                    {repair.client && (
                      <WhatsAppButton client={repair.client} repair={repair} isBravo={true} />
                    )}

                    <button
                      type="button"
                      className="p-2 rounded-lg border border-white/[0.08] bg-[#0f1116] text-[#949ba8] hover:text-rose-300 hover:border-rose-500/35 hover:bg-rose-500/10 cursor-pointer transition-colors"
                      onClick={(e) => handleDeleteRepair(repair.id, repair.order_number, e)}
                      title="Eliminar orden"
                      aria-label={`Eliminar orden ${repair.order_number}`}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      ) : (
        /* Vista de tabla operativa */
        <div className="overflow-x-auto bg-[#14171d] border border-white/[0.08] rounded-xl bravo-scrollbar">
          <table className="w-full text-left border-collapse min-w-[780px]">
            <thead>
              <tr className="border-b border-white/[0.08] bg-[#0f1116] text-[11px] font-medium text-[#7c8492] uppercase tracking-wider">
                <th className="py-3 px-4">Orden</th>
                <th className="py-3 px-4">Detalle / Producto</th>
                <th className="py-3 px-4">Cliente</th>
                <th className="py-3 px-4">Estado</th>
                <th className="py-3 px-4">Entrega</th>
                <th className="py-3 px-4 text-right">Costo / Saldo</th>
                <th className="py-3 px-4 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] text-xs">
              {filtered.map((repair) => {
                const cost = parseFloat(repair.repair_cost || 0)
                const deposit = parseFloat(repair.deposit || 0)
                const balance = Math.max(0, cost - deposit)
                const fullyPaid = cost > 0 && balance <= 0
                const itemsCount = repair.items?.length || 0

                return (
                  <tr
                    key={repair.id}
                    onClick={() => navigate(`/bravo/orders/${repair.id}`)}
                    className="hover:bg-white/[0.025] transition-colors cursor-pointer"
                  >
                    <td className="py-3.5 px-4 font-mono font-semibold text-[#e0b45a] tabular-nums whitespace-nowrap">
                      {repair.order_number}
                    </td>

                    <td className="py-3.5 px-4">
                      <div className="flex items-center gap-2">
                        <div className="min-w-0">
                          <p className="font-medium text-[#f3f4f6] capitalize truncate max-w-[260px]">
                            {repair.model || `${repair.device_type || 'Pedido'} ${repair.brand || ''}`.trim()}
                          </p>
                          <div className="flex items-center gap-2 mt-0.5">
                            {repair.print_technique && (
                              <span className="text-[11px] text-[#7c8492] font-mono uppercase">
                                {repair.print_technique.replace(/_/g, ' ')}
                              </span>
                            )}
                            {itemsCount > 1 && (
                              <span className="text-[11px] text-[#949ba8] font-mono">· {itemsCount} ítems</span>
                            )}
                          </div>
                        </div>
                      </div>
                    </td>

                    <td className="py-3.5 px-4 text-[#c7cdd8]">{repair.client?.name || '—'}</td>

                    <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={repair.status} />
                      </div>
                    </td>

                    <td className="py-3.5 px-4 font-mono text-xs text-[#949ba8] whitespace-nowrap">
                      {repair.estimated_delivery
                        ? new Date(`${repair.estimated_delivery}T00:00:00`).toLocaleDateString('es-CL')
                        : '—'}
                    </td>

                    <td className="py-3.5 px-4 text-right font-mono tabular-nums whitespace-nowrap">
                      <span className="font-semibold text-[#f3f4f6]">${cost.toLocaleString('es-CL')}</span>
                      <p
                        className={`text-[11px] ${
                          fullyPaid
                            ? 'text-emerald-400'
                            : cost === 0
                              ? 'text-[#7c8492]'
                              : 'text-[#e0b45a]'
                        }`}
                      >
                        {fullyPaid
                          ? 'Pagado'
                          : cost === 0
                            ? 'Sin cotizar'
                            : `$${balance.toLocaleString('es-CL')} pend.`}
                      </p>
                    </td>

                    <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center justify-end gap-1.5">
                        <StatusDropdown repair={repair} onUpdate={handleStatusUpdate} />
                        {repair.client && (
                          <WhatsAppButton client={repair.client} repair={repair} isBravo={true} />
                        )}
                        <button
                          type="button"
                          className="p-1.5 rounded-lg border border-white/[0.08] bg-[#0f1116] text-[#949ba8] hover:text-rose-300 hover:border-rose-500/35 hover:bg-rose-500/10 cursor-pointer transition-colors"
                          onClick={(e) => handleDeleteRepair(repair.id, repair.order_number, e)}
                          title="Eliminar orden"
                          aria-label={`Eliminar orden ${repair.order_number}`}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Paginación */}
      {!loading && (
        <nav
          aria-label="Paginación de órdenes Bravo"
          className="flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.07] pt-4"
        >
          <span className="text-xs text-[#949ba8] font-mono tabular-nums">
            Página {page + 1} · {repairs.length} órdenes visibles
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page === 0}
              onClick={() => setPage((current) => Math.max(0, current - 1))}
              className="h-9 px-3.5 rounded-lg border border-white/[0.09] bg-[#14171d] hover:bg-[#191d25] text-xs font-medium text-[#d6dbe3] disabled:opacity-35 disabled:cursor-not-allowed cursor-pointer transition-colors"
            >
              Anterior
            </button>
            <button
              type="button"
              disabled={repairs.length < 20}
              onClick={() => setPage((current) => current + 1)}
              className="h-9 px-3.5 rounded-lg border border-white/[0.09] bg-[#14171d] hover:bg-[#191d25] text-xs font-medium text-[#d6dbe3] disabled:opacity-35 disabled:cursor-not-allowed cursor-pointer transition-colors"
            >
              Siguiente
            </button>
          </div>
        </nav>
      )}

      {/* Modal: Cobro de Entrega */}
      <AnimatePresence>
        {showPaymentModal && selectedRepairForDelivery && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-xs"
            onClick={() => setShowPaymentModal(false)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              transition={{ duration: 0.14 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-md shadow-[0_24px_64px_rgba(0,0,0,0.6)] space-y-5 text-left"
            >
              <div className="flex justify-between items-start border-b border-white/[0.08] pb-4">
                <div>
                  <h3 className="text-base font-bold text-[#f3f4f6] flex items-center gap-2">
                    <DollarSign size={17} className="text-emerald-400" />
                    Cobro de Entrega
                  </h3>
                  <p className="text-xs text-[#949ba8] font-mono mt-0.5">
                    Orden {selectedRepairForDelivery.order_number}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowPaymentModal(false)}
                  className="p-1.5 hover:bg-white/[0.06] rounded-lg text-[#949ba8] hover:text-white cursor-pointer"
                  aria-label="Cerrar modal"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="bg-[#0f1116] border border-white/[0.07] p-4 rounded-xl space-y-2 text-xs font-mono tabular-nums">
                <div className="flex justify-between text-[#949ba8]">
                  <span>Costo Total</span>
                  <span className="font-semibold text-[#f3f4f6]">
                    ${parseFloat(selectedRepairForDelivery.repair_cost || 0).toLocaleString('es-CL')}
                  </span>
                </div>
                <div className="flex justify-between text-[#949ba8]">
                  <span>Abono Registrado</span>
                  <span className="font-semibold text-emerald-400">
                    -${parseFloat(selectedRepairForDelivery.deposit || 0).toLocaleString('es-CL')}
                  </span>
                </div>
                <div className="flex justify-between border-t border-white/[0.07] pt-2 text-sm font-semibold">
                  <span className="text-[#d6dbe3]">Saldo Pendiente</span>
                  <span className="text-[#e0b45a]">
                    $
                    {Math.max(
                      0,
                      parseFloat(selectedRepairForDelivery.repair_cost || 0) -
                        parseFloat(selectedRepairForDelivery.deposit || 0)
                    ).toLocaleString('es-CL')}
                  </span>
                </div>
              </div>

              <div className="space-y-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#d6dbe3] block">Monto a cobrar (CLP)</label>
                  <div className="relative">
                    <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-xs font-mono text-[#7c8492]">
                      $
                    </span>
                    <input
                      type="text"
                      inputMode="numeric"
                      value={paymentAmount}
                      onChange={(e) => setPaymentAmount(sanitizeClpInput(e.target.value))}
                      className="w-full h-10 bg-[#0c0e12] border border-white/[0.1] rounded-lg pl-7 pr-3 text-sm text-[#f3f4f6] font-mono tabular-nums font-semibold"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#d6dbe3] block">Medio de pago</label>
                  <select
                    value={paymentMethod}
                    onChange={(e) => setPaymentMethod(e.target.value)}
                    className="w-full h-10 bg-[#0c0e12] border border-white/[0.1] rounded-lg px-3 text-xs text-[#f3f4f6]"
                  >
                    <option value="efectivo">Efectivo</option>
                    <option value="transferencia">Transferencia</option>
                    <option value="debito">Débito</option>
                    <option value="credito">Crédito</option>
                  </select>
                </div>

                <div className="flex gap-2.5 pt-1">
                  <button
                    type="button"
                    onClick={() => setShowPaymentModal(false)}
                    className="flex-1 h-10 rounded-lg border border-white/[0.1] bg-[#0f1116] hover:bg-white/[0.04] text-xs font-medium text-[#c7cdd8] cursor-pointer transition-colors"
                  >
                    Cancelar
                  </button>
                  <button
                    type="button"
                    onClick={handleDeliverConfirm}
                    disabled={deliveringStatus}
                    className="flex-1 h-10 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 disabled:opacity-50 cursor-pointer transition-colors"
                  >
                    <CheckCircle2 size={15} />
                    <span>Confirmar y Entregar</span>
                  </button>
                </div>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Modal: Control de Calidad (QA) */}
      <AnimatePresence>
        {showQAModal && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-xs"
            onClick={() => setShowQAModal(false)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              transition={{ duration: 0.14 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-md shadow-[0_24px_64px_rgba(0,0,0,0.6)] space-y-5 text-left"
            >
              <div className="flex justify-between items-start border-b border-white/[0.08] pb-4">
                <div>
                  <h3 className="text-base font-bold text-[#f3f4f6] flex items-center gap-2">
                    <ShieldCheck size={17} className="text-[#e0b45a]" />
                    Control de Calidad (QA)
                  </h3>
                  <p className="text-xs text-[#949ba8] mt-0.5">
                    Verificación requerida antes de marcar como Listo
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowQAModal(false)}
                  className="p-1.5 hover:bg-white/[0.06] rounded-lg text-[#949ba8] hover:text-white cursor-pointer"
                  aria-label="Cerrar modal"
                >
                  <X size={16} />
                </button>
              </div>

              <form onSubmit={handleSubmitQA} className="space-y-4">
                <div className="space-y-1.5 bg-[#0f1116] p-3 border border-white/[0.07] rounded-xl">
                  {[
                    { key: 'hilos_cortados', label: 'Hilos cortados y terminación limpia' },
                    { key: 'sin_manchas', label: 'Sin manchas de tinta ni marcas de plancha' },
                    { key: 'curado_temperatura', label: 'Curado y fijación térmica verificados' },
                    { key: 'empaque_correcto', label: 'Empaque y rotulado listos para entrega' },
                  ].map((item) => (
                    <label
                      key={item.key}
                      className="flex items-center gap-3 cursor-pointer px-2.5 py-2 hover:bg-white/[0.03] rounded-lg transition-colors"
                    >
                      <input
                        type="checkbox"
                        checked={qaChecklist[item.key]}
                        onChange={(e) =>
                          setQaChecklist({ ...qaChecklist, [item.key]: e.target.checked })
                        }
                        className="w-4 h-4 accent-[#e0b45a] rounded cursor-pointer"
                      />
                      <span className="text-xs font-medium text-[#e5e7eb]">{item.label}</span>
                    </label>
                  ))}
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#d6dbe3] block">
                    Observaciones del inspector (opcional)
                  </label>
                  <textarea
                    rows={2}
                    value={qaComments}
                    onChange={(e) => setQaComments(e.target.value)}
                    placeholder="Detalles sobre la revisión técnica..."
                    className="w-full bg-[#0c0e12] border border-white/[0.1] rounded-lg p-3 text-xs text-[#f3f4f6] placeholder-[#646b78] resize-none"
                  />
                </div>

                <button
                  type="submit"
                  className="w-full h-10 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
                >
                  <CheckCircle2 size={15} />
                  <span>Aprobar QA y Pasar a Listo</span>
                </button>
              </form>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  )
}
