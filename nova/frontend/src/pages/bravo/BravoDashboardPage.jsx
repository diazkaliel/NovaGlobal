import { useState, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Palette, Package, Calendar as CalendarIcon, Clock, ArrowRight, User,
  Plus, CheckCircle2, ChevronRight, AlertCircle, DollarSign, Image as ImageIcon,
  AlertTriangle, Zap, Search, Layers, X, Download,
  RefreshCw, ShieldCheck, ClipboardCheck,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { getBravoOrders, getBravoOrderCounts, updateBravoOrderStatus } from '../../api/bravo'
import { createQAInspection } from '../../api/bravoBlueprint'
import BravoBackground from '../../components/bravo/BravoBackground'
import BravoCalendar from '../../components/bravo/BravoCalendar'
import WhatsAppButton from '../../components/WhatsAppButton'
import { generateBravoClientPDF } from '../../utils/generateBravoPDF'
import api from '../../api/client'

const KANBAN_COLUMNS = [
  {
    id: 'design',
    title: 'Cotizado y Diseño',
    subtitle: 'Esperando abono o aprobación',
    icon: Palette,
    statuses: ['presupuesto_enviado', 'recibido', 'diagnostico', 'diseno_aprobado'],
    dotColor: '#a78bfa',
  },
  {
    id: 'production',
    title: 'En Producción',
    subtitle: 'Estampado y taller activo',
    icon: Zap,
    statuses: ['en_reparacion', 'esperando_repuesto', 'critico', 'en_garantia'],
    dotColor: '#38bdf8',
  },
  {
    id: 'ready',
    title: 'Listo para Entrega',
    subtitle: 'Terminados en mesón',
    icon: CheckCircle2,
    statuses: ['listo'],
    dotColor: '#10b981',
  },
]

const TECHNIQUE_PILLS = {
  dtf_textil: 'bg-indigo-500/12 text-indigo-300 border-indigo-400/25',
  sublimacion: 'bg-pink-500/12 text-pink-300 border-pink-400/25',
  vinilo: 'bg-amber-500/12 text-amber-300 border-amber-400/25',
  dtf_uv: 'bg-sky-500/12 text-sky-300 border-sky-400/25',
  serigrafia: 'bg-orange-500/12 text-orange-300 border-orange-400/25',
}

export default function BravoDashboardPage() {
  const navigate = useNavigate()
  const [orders, setOrders] = useState([])
  const [productsCount, setProductsCount] = useState(0)
  const [counts, setCounts] = useState({ by_status: {}, total: 0, overdue: 0 })
  const [loading, setLoading] = useState(true)

  const [kanbanSearch, setKanbanSearch] = useState('')
  const [techniqueFilter, setTechniqueFilter] = useState('all')

  const [deliveryModalOrder, setDeliveryModalOrder] = useState(null)
  const [paymentMethod, setPaymentMethod] = useState('transferencia')
  const [delivering, setDelivering] = useState(false)
  const [actionError, setActionError] = useState('')

  const [qaModalOrder, setQaModalOrder] = useState(null)
  const [qaChecklist, setQaChecklist] = useState({
    hilos_cortados: true,
    sin_manchas: true,
    curado_temperatura: true,
    empaque_correcto: true,
  })
  const [qaComments, setQaComments] = useState('')
  const [qaSubmitting, setQaSubmitting] = useState(false)

  const fetchData = async (showLoading = true) => {
    if (showLoading) setLoading(true)
    try {
      const [repairsRes, countsRes, inventoryCountsRes] = await Promise.all([
        getBravoOrders({ active_only: true, exclude_pending: true, limit: 100 }),
        getBravoOrderCounts().catch(() => ({ data: { by_status: {}, total: 0, overdue: 0 } })),
        api.get('/bravo/inventory/counts').catch(() => ({ data: { total: 0 } })),
      ])
      setOrders(repairsRes.data || [])
      setCounts(countsRes.data || { by_status: {}, total: 0, overdue: 0 })
      setProductsCount(inventoryCountsRes.data?.total || 0)
    } catch (err) {
      console.error('Error fetching dashboard data:', err)
    } finally {
      if (showLoading) setLoading(false)
    }
  }

  useEffect(() => {
    fetchData()
  }, [])

  const pendingApprovalsCount = counts.by_status?.pendiente || 0

  const activeOrders = orders.filter(
    (o) => !['entregado', 'cancelado', 'pendiente'].includes(o.status)
  )

  const filteredActiveOrders = activeOrders.filter((o) => {
    const q = kanbanSearch.trim().toLowerCase()
    const matchSearch =
      !q ||
      (o.order_number || '').toLowerCase().includes(q) ||
      (o.client?.name || '').toLowerCase().includes(q) ||
      (o.model || '').toLowerCase().includes(q) ||
      (o.brand || '').toLowerCase().includes(q) ||
      (o.device_type || '').toLowerCase().includes(q)

    const matchTech =
      techniqueFilter === 'all' ||
      (o.print_technique || '').toLowerCase() === techniqueFilter.toLowerCase()

    return matchSearch && matchTech
  })

  const getNextStageLabel = (orderItem) => {
    if (['recibido', 'diagnostico', 'presupuesto_enviado', 'diseno_aprobado'].includes(orderItem.status)) {
      return 'A Producción'
    }
    if (orderItem.status === 'esperando_repuesto') {
      return 'Retomar'
    }
    if (['en_reparacion', 'critico', 'en_garantia'].includes(orderItem.status)) {
      return 'Listo y Avisar'
    }
    if (orderItem.status === 'listo') {
      return 'Entregar'
    }
    return 'Avanzar'
  }

  const handleQuickAdvance = async (orderItem) => {
    setActionError('')
    let nextStatus = ''

    if (['recibido', 'diagnostico', 'presupuesto_enviado', 'diseno_aprobado', 'esperando_repuesto'].includes(orderItem.status)) {
      nextStatus = 'en_reparacion'
    } else if (['en_reparacion', 'critico', 'en_garantia'].includes(orderItem.status)) {
      nextStatus = 'listo'
    } else if (orderItem.status === 'listo') {
      const total = parseFloat(orderItem.repair_cost || 0)
      const deposit = parseFloat(orderItem.deposit || 0)
      if (total - deposit > 0) {
        setDeliveryModalOrder(orderItem)
        return
      }
      nextStatus = 'entregado'
    }

    if (!nextStatus) return

    const previousOrders = [...orders]
    setOrders((prev) => prev.map((o) => (o.id === orderItem.id ? { ...o, status: nextStatus } : o)))

    try {
      await updateBravoOrderStatus(orderItem.id, {
        new_status: nextStatus,
        note: 'Estado avanzado desde el tablero de taller',
        notify_whatsapp: nextStatus === 'listo',
      })
      await fetchData(false)
    } catch (err) {
      console.error(err)
      setOrders(previousOrders)
      if (err.response?.status === 422 && nextStatus === 'listo') {
        setQaModalOrder(orderItem)
        setQaChecklist({
          hilos_cortados: true,
          sin_manchas: true,
          curado_temperatura: true,
          empaque_correcto: true,
        })
        setQaComments('')
      } else {
        setActionError(err.response?.data?.detail || 'No se pudo actualizar el estado de la orden.')
      }
    }
  }

  const handleConfirmQA = async (e) => {
    e.preventDefault()
    if (!qaModalOrder) return
    setQaSubmitting(true)
    try {
      const passed = Object.values(qaChecklist).every((val) => val === true)
      if (!passed) {
        setActionError('Debes marcar todos los puntos de calidad para aprobar la orden.')
        setQaSubmitting(false)
        return
      }
      await createQAInspection({
        order_id: qaModalOrder.id,
        checklist_results: qaChecklist,
        passed: true,
        comments: qaComments || 'Control de calidad aprobado desde el tablero',
      })
      await updateBravoOrderStatus(qaModalOrder.id, {
        new_status: 'listo',
        note: 'Control de calidad aprobado y orden marcada como Lista',
        notify_whatsapp: true,
      })
      setQaModalOrder(null)
      await fetchData(false)
    } catch (err) {
      console.error(err)
      setActionError(err.response?.data?.detail || 'Error al guardar el control de calidad.')
    } finally {
      setQaSubmitting(false)
    }
  }

  const handleConfirmDelivery = async () => {
    if (!deliveryModalOrder) return
    setDelivering(true)
    setActionError('')

    const targetId = deliveryModalOrder.id
    const previousOrders = [...orders]
    setOrders((prev) => prev.map((o) => (o.id === targetId ? { ...o, status: 'entregado' } : o)))
    setDeliveryModalOrder(null)

    try {
      const balance = parseFloat(deliveryModalOrder.repair_cost || 0) - parseFloat(deliveryModalOrder.deposit || 0)
      await updateBravoOrderStatus(targetId, {
        new_status: 'entregado',
        note: 'Pedido entregado y saldo cancelado en caja taller.',
        payment_amount: balance,
        payment_method: paymentMethod,
      })
      await fetchData(false)
    } catch (err) {
      console.error(err)
      setOrders(previousOrders)
      setActionError('Ocurrió un error al procesar el pago y entrega.')
    } finally {
      setDelivering(false)
    }
  }

  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const overdueOrders = activeOrders.filter((o) => {
    if (!o.estimated_delivery) return false
    const del = new Date(`${o.estimated_delivery}T00:00:00`)
    return del < today
  })

  const stats = [
    {
      label: 'En Taller',
      value: activeOrders.length,
      sub: 'Órdenes activas hoy',
      icon: Layers,
      accent: 'text-[#e0b45a]',
      highlight: false,
    },
    {
      label: 'Por Aprobar',
      value: pendingApprovalsCount,
      sub: pendingApprovalsCount > 0 ? 'Pendientes de cotizar' : 'Bandeja al día',
      icon: ClipboardCheck,
      accent: pendingApprovalsCount > 0 ? 'text-amber-300' : 'text-[#8e95a2]',
      highlight: pendingApprovalsCount > 0 ? 'amber' : false,
      onClick: () => navigate('/bravo/approvals'),
    },
    {
      label: 'Entregados',
      value: counts.by_status?.entregado || 0,
      sub: `${productsCount} ítems en catálogo`,
      icon: CheckCircle2,
      accent: 'text-emerald-400',
      highlight: false,
    },
    {
      label: 'Atrasados',
      value: overdueOrders.length,
      sub: overdueOrders.length > 0 ? 'Requieren prioridad' : 'Todas las fechas al día',
      icon: overdueOrders.length > 0 ? AlertTriangle : Clock,
      accent: overdueOrders.length > 0 ? 'text-rose-400' : 'text-[#8e95a2]',
      highlight: overdueOrders.length > 0 ? 'rose' : false,
    },
  ]

  return (
    <div className="max-w-[1440px] mx-auto space-y-6 pb-16 text-left">
      <BravoBackground />

      {/* Encabezado ejecutivo limpio */}
      <header className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-5 border-b border-white/[0.07]">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2.5 text-xs text-[#949ba8]">
            <span className="inline-flex items-center gap-1.5 font-medium text-emerald-400">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              Taller Quillota
            </span>
            <span className="text-white/15">·</span>
            <span className="capitalize">
              {new Date().toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long' })}
            </span>
          </div>
          <h1 className="text-2xl md:text-[26px] font-bold text-[#f3f4f6] tracking-tight">
            Panel de Producción
          </h1>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={() => navigate('/bravo/cash-register')}
            className="h-9 px-3.5 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-white/[0.09] text-[#d6dbe3] hover:text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <DollarSign size={14} className="text-emerald-400" />
            <span>Caja Chica</span>
          </button>

          <button
            type="button"
            onClick={() => fetchData(false)}
            className="h-9 w-9 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-white/[0.09] text-[#949ba8] hover:text-white inline-flex items-center justify-center transition-colors cursor-pointer"
            title="Actualizar tablero"
            aria-label="Actualizar tablero"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </button>

          <button
            type="button"
            onClick={() => navigate('/bravo/orders/new')}
            className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold inline-flex items-center gap-1.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.35)] transition-colors cursor-pointer"
          >
            <Plus size={15} strokeWidth={2.4} />
            <span>Nuevo Pedido</span>
          </button>
        </div>
      </header>

      {/* Fila de KPIs sobrios */}
      <section aria-label="Resumen operativo" className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {stats.map((stat) => {
          const Icon = stat.icon
          const borderStyle =
            stat.highlight === 'rose'
              ? 'border-rose-500/35 bg-rose-500/[0.04]'
              : stat.highlight === 'amber'
                ? 'border-[#e0b45a]/35 bg-[#e0b45a]/[0.05] hover:border-[#e0b45a]/55 cursor-pointer'
                : 'border-white/[0.075] bg-[#14171d]'

          return (
            <div
              key={stat.label}
              onClick={stat.onClick}
              role={stat.onClick ? 'button' : undefined}
              tabIndex={stat.onClick ? 0 : undefined}
              onKeyDown={(e) => {
                if (stat.onClick && (e.key === 'Enter' || e.key === ' ')) {
                  e.preventDefault()
                  stat.onClick()
                }
              }}
              className={`rounded-xl border p-4 flex items-start justify-between gap-3 transition-colors shadow-[inset_0_1px_0_rgba(255,255,255,0.03)] ${borderStyle}`}
            >
              <div className="min-w-0">
                <p className="text-xs font-medium text-[#949ba8]">{stat.label}</p>
                <p className="text-[28px] leading-none font-bold text-[#f3f4f6] mt-2 font-mono bravo-tabular">
                  {stat.value}
                </p>
                <p className="text-[11px] text-[#7a8290] mt-2 truncate">{stat.sub}</p>
              </div>
              <div className="w-9 h-9 rounded-lg bg-white/[0.035] border border-white/[0.06] flex items-center justify-center shrink-0">
                <Icon size={17} className={stat.accent} />
              </div>
            </div>
          )
        })}
      </section>

      {/* Franja destacada de Por Aprobar */}
      {pendingApprovalsCount > 0 && (
        <div className="rounded-xl border border-[#e0b45a]/30 bg-[#171510] px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-[#e0b45a]/15 border border-[#e0b45a]/30 flex items-center justify-center text-[#e0b45a] shrink-0">
              <ClipboardCheck size={16} />
            </div>
            <div>
              <p className="text-sm font-semibold text-[#f3f4f6]">
                {pendingApprovalsCount}{' '}
                {pendingApprovalsCount === 1
                  ? 'solicitud esperando aprobación y precio'
                  : 'solicitudes esperando aprobación y precio'}
              </p>
              <p className="text-xs text-[#a49c8c]">
                Están separadas del taller para que revises el diseño, asignes insumos y envíes el costo por WhatsApp.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => navigate('/bravo/approvals')}
            className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold inline-flex items-center justify-center gap-1.5 shrink-0 cursor-pointer transition-colors"
          >
            <span>Revisar Por Aprobar</span>
            <ArrowRight size={14} />
          </button>
        </div>
      )}

      {/* Barra de búsqueda y filtros */}
      <section className="space-y-4">
        <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6e7684]" />
            <input
              type="text"
              placeholder="Buscar orden, cliente o producto..."
              value={kanbanSearch}
              onChange={(e) => setKanbanSearch(e.target.value)}
              className="w-full h-9 bg-[#14171d] border border-white/[0.08] hover:border-white/[0.15] rounded-lg pl-9 pr-8 text-xs text-[#f3f4f6] placeholder:text-[#6e7684]"
            />
            {kanbanSearch && (
              <button
                type="button"
                onClick={() => setKanbanSearch('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#6e7684] hover:text-white cursor-pointer"
                aria-label="Limpiar búsqueda"
              >
                <X size={13} />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 justify-between lg:justify-end">
            <div className="inline-flex items-center p-1 rounded-lg bg-[#0f1116] border border-white/[0.07] gap-0.5">
              {[
                { key: 'all', label: 'Todas' },
                { key: 'dtf_textil', label: 'DTF Textil' },
                { key: 'sublimacion', label: 'Sublimación' },
                { key: 'vinilo', label: 'Vinilo' },
                { key: 'dtf_uv', label: 'DTF UV' },
              ].map((t) => (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setTechniqueFilter(t.key)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                    techniqueFilter === t.key
                      ? 'bg-white/[0.10] text-white'
                      : 'text-[#8e95a2] hover:text-[#d6dbe3]'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => navigate('/bravo/orders')}
              className="h-9 px-3 rounded-lg bg-[#14171d] hover:bg-[#191d25] border border-white/[0.08] text-xs font-medium text-[#b8bec9] hover:text-white inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <span>Ver todas</span>
              <ArrowRight size={13} />
            </button>
          </div>
        </div>

        {actionError && (
          <div className="p-3.5 rounded-xl bg-rose-950/40 border border-rose-500/35 text-rose-200 text-xs font-medium flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-2">
              <AlertCircle size={15} className="text-rose-400 shrink-0" />
              {actionError}
            </span>
            <button type="button" onClick={() => setActionError('')} className="text-rose-300 hover:text-white cursor-pointer">
              <X size={14} />
            </button>
          </div>
        )}

        {/* Tablero Kanban de 3 columnas sobrias */}
        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 min-h-[460px]">
            {[1, 2, 3].map((idx) => (
              <div key={idx} className="rounded-2xl bg-[#0f1116] border border-white/[0.06] animate-pulse h-96" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-start">
            {KANBAN_COLUMNS.map((col) => {
              const colOrders = filteredActiveOrders.filter((o) => col.statuses.includes(o.status))

              return (
                <div
                  key={col.id}
                  className="rounded-2xl bg-[#0f1116] border border-white/[0.07] p-3 flex flex-col min-h-[480px]"
                >
                  <div className="px-2 py-2 mb-2.5 flex items-center justify-between border-b border-white/[0.06]">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span
                        className="w-2 h-2 rounded-full shrink-0"
                        style={{ backgroundColor: col.dotColor }}
                      />
                      <div className="min-w-0">
                        <h2 className="text-[13px] font-semibold text-[#f3f4f6] leading-tight truncate">
                          {col.title}
                        </h2>
                        <p className="text-[11px] text-[#6e7684] truncate">{col.subtitle}</p>
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-md bg-white/[0.05] border border-white/[0.07] font-mono text-xs font-medium text-[#b8bec9]">
                      {colOrders.length}
                    </span>
                  </div>

                  <div className="space-y-2.5 flex-1 overflow-y-auto max-h-[650px] pr-0.5 bravo-scrollbar">
                    <AnimatePresence initial={false}>
                      {colOrders.length === 0 ? (
                        <div className="h-36 border border-dashed border-white/[0.07] rounded-xl flex flex-col items-center justify-center text-center p-4 bg-white/[0.01]">
                          <Package size={18} className="text-[#4a5160] mb-1.5" />
                          <p className="text-xs font-medium text-[#6e7684]">Sin órdenes en esta etapa</p>
                        </div>
                      ) : (
                        colOrders.map((order) => {
                          const total = parseFloat(order.repair_cost || 0)
                          const deposit = parseFloat(order.deposit || 0)
                          const balance = Math.max(0, total - deposit)
                          const paidPct = total > 0 ? Math.min(100, Math.round((deposit / total) * 100)) : 0
                          const fullyPaid = balance <= 0 && total > 0

                          let urgency = 'normal'
                          let urgencyLabel = ''
                          let urgencyChipClass = 'text-[#949ba8] bg-white/[0.04] border-white/[0.08]'

                          if (order.estimated_delivery) {
                            const todayMs = new Date().setHours(0, 0, 0, 0)
                            const delMs = new Date(`${order.estimated_delivery}T00:00:00`).getTime()
                            const diffDays = Math.ceil((delMs - todayMs) / (1000 * 60 * 60 * 24))

                            if (diffDays < 0) {
                              urgency = 'overdue'
                              urgencyLabel = `Atrasado ${Math.abs(diffDays)}d`
                              urgencyChipClass = 'text-rose-300 bg-rose-500/12 border-rose-500/30 font-medium'
                            } else if (diffDays === 0) {
                              urgency = 'today'
                              urgencyLabel = 'Entrega hoy'
                              urgencyChipClass = 'text-amber-300 bg-amber-500/12 border-amber-400/30 font-medium'
                            } else if (diffDays <= 2) {
                              urgency = 'soon'
                              urgencyLabel = `En ${diffDays}d`
                              urgencyChipClass = 'text-amber-200/90 bg-amber-500/10 border-amber-400/20'
                            } else {
                              urgencyLabel = new Date(`${order.estimated_delivery}T00:00:00`).toLocaleDateString('es-CL', {
                                day: '2-digit',
                                month: 'short',
                              })
                            }
                          }

                          const techClass =
                            TECHNIQUE_PILLS[order.print_technique?.toLowerCase()] ||
                            'bg-white/[0.05] text-[#949ba8] border-white/[0.08]'

                          return (
                            <motion.article
                              layoutId={`card-${order.id}`}
                              key={order.id}
                              initial={{ opacity: 0, y: 6 }}
                              animate={{ opacity: 1, y: 0 }}
                              exit={{ opacity: 0, scale: 0.98 }}
                              transition={{ duration: 0.15 }}
                              onClick={() => navigate(`/bravo/orders/${order.id || order.order_number}`)}
                              className={`rounded-xl bg-[#14171d] hover:bg-[#181c24] border p-3.5 space-y-3 cursor-pointer transition-colors shadow-[inset_0_1px_0_rgba(255,255,255,0.035)] ${
                                urgency === 'overdue'
                                  ? 'border-rose-500/35 hover:border-rose-400/55'
                                  : 'border-white/[0.075] hover:border-white/[0.16]'
                              }`}
                            >
                              {order.design_file_url && (
                                <div className="w-full h-28 rounded-lg overflow-hidden border border-white/[0.07] relative bg-[#0b0c0f]">
                                  <img
                                    src={
                                      order.design_file_url.startsWith('http')
                                        ? order.design_file_url
                                        : `${api.defaults.baseURL}${order.design_file_url}`
                                    }
                                    alt="Diseño adjunto"
                                    className="w-full h-full object-cover"
                                  />
                                  <span className="absolute top-2 right-2 bg-[#0b0c0f]/80 px-2 py-0.5 rounded-md border border-white/10 inline-flex items-center gap-1 text-[10px] font-medium text-[#e0b45a]">
                                    <ImageIcon size={10} /> Diseño
                                  </span>
                                </div>
                              )}

                              {/* Fila superior: código + etiquetas */}
                              <div className="flex items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span className="font-mono text-xs font-semibold text-[#e0b45a]">
                                    {order.order_number}
                                  </span>
                                  {Array.isArray(order.items) && order.items.length > 1 && (
                                    <span className="px-1.5 py-0.5 rounded bg-white/[0.06] text-[10px] font-medium text-[#d6dbe3]">
                                      {order.items.length} objetos
                                    </span>
                                  )}
                                  {order.status === 'esperando_repuesto' && (
                                    <span className="px-1.5 py-0.5 rounded bg-orange-500/15 border border-orange-400/30 text-[10px] font-medium text-orange-300">
                                      Falta insumo
                                    </span>
                                  )}
                                </div>

                                {order.print_technique && (
                                  <span className={`px-2 py-0.5 rounded-md text-[10px] font-medium border capitalize ${techClass}`}>
                                    {order.print_technique.replace('_', ' ')}
                                  </span>
                                )}
                              </div>

                              {/* Título y cliente */}
                              <div className="space-y-1">
                                <h3 className="text-[13px] font-semibold text-[#f3f4f6] leading-snug truncate">
                                  {order.device_type || order.model || 'Personalización'}
                                </h3>
                                <p className="text-xs text-[#8e95a2] truncate">
                                  {order.model}
                                  {order.brand && order.brand !== 'Personalizado' && order.brand !== 'Pedido Multi-Objeto'
                                    ? ` · ${order.brand}`
                                    : ''}
                                </p>
                              </div>

                              <div className="flex items-center justify-between gap-2 pt-2 border-t border-white/[0.06]">
                                <div className="flex items-center gap-1.5 text-xs text-[#c5cbd6] min-w-0">
                                  <User size={13} className="text-[#6e7684] shrink-0" />
                                  <span className="truncate font-medium">{order.client?.name || 'Cliente'}</span>
                                </div>
                                {order.client?.phone && (
                                  <div onClick={(e) => e.stopPropagation()}>
                                    <WhatsAppButton client={order.client} repair={order} isBravo={true} />
                                  </div>
                                )}
                              </div>

                              {/* Progreso de pago */}
                              {total > 0 && (
                                <div className="space-y-1.5">
                                  <div className="flex items-center justify-between text-[11px] font-mono">
                                    <span className="text-[#8e95a2]">${total.toLocaleString('es-CL')}</span>
                                    <span className={fullyPaid ? 'text-emerald-400 font-medium' : 'text-[#e0b45a]'}>
                                      {fullyPaid ? 'Pagado' : `Saldo $${balance.toLocaleString('es-CL')}`}
                                    </span>
                                  </div>
                                  <div className="w-full h-1 bg-white/[0.06] rounded-full overflow-hidden">
                                    <div
                                      className={`h-full rounded-full transition-all duration-300 ${
                                        fullyPaid ? 'bg-emerald-400' : 'bg-[#e0b45a]'
                                      }`}
                                      style={{ width: `${paidPct}%` }}
                                    />
                                  </div>
                                </div>
                              )}

                              {/* Pie: fecha + acciones */}
                              <div className="flex items-center justify-between pt-2 border-t border-white/[0.06] gap-2">
                                {order.estimated_delivery ? (
                                  <span className={`px-2 py-0.5 rounded-md text-[11px] border inline-flex items-center gap-1 ${urgencyChipClass}`}>
                                    {urgency === 'overdue' ? <AlertTriangle size={11} /> : <CalendarIcon size={11} />}
                                    <span>{urgencyLabel}</span>
                                  </span>
                                ) : (
                                  <span className="text-[11px] text-[#5e6673]">Sin fecha</span>
                                )}

                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      generateBravoClientPDF(order, order.client)
                                    }}
                                    className="h-7 w-7 rounded-lg bg-white/[0.04] hover:bg-white/[0.09] border border-white/[0.08] text-[#949ba8] hover:text-white inline-flex items-center justify-center transition-colors cursor-pointer"
                                    title="Descargar comprobante PDF"
                                    aria-label="Descargar PDF"
                                  >
                                    <Download size={12} />
                                  </button>

                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      handleQuickAdvance(order)
                                    }}
                                    className="h-7 px-2.5 rounded-lg bg-white/[0.06] hover:bg-[#e0b45a] text-[#e5e7eb] hover:text-[#0b0c0f] border border-white/[0.10] hover:border-[#e0b45a] text-[11px] font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
                                  >
                                    <span>{getNextStageLabel(order)}</span>
                                    <ChevronRight size={12} />
                                  </button>
                                </div>
                              </div>
                            </motion.article>
                          )
                        })
                      )}
                    </AnimatePresence>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Calendario Integrado */}
      <section className="space-y-3 pt-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#f3f4f6] flex items-center gap-2">
            <CalendarIcon size={15} className="text-[#e0b45a]" />
            <span>Planificación de Entregas</span>
          </h2>
        </div>
        <div className="rounded-2xl bg-[#14171d] border border-white/[0.075] p-2 overflow-hidden">
          <div id="bravo-calendar" aria-label="Calendario de entregas BRAVO">
            <BravoCalendar />
          </div>
        </div>
      </section>

      {/* MODAL DE ENTREGA RÁPIDA CON COBRO */}
      <AnimatePresence>
        {deliveryModalOrder && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-xs">
            <motion.div
              initial={{ scale: 0.97, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.97, opacity: 0 }}
              transition={{ duration: 0.15 }}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-md shadow-2xl space-y-5 text-left"
            >
              <div className="flex justify-between items-start border-b border-white/[0.07] pb-4">
                <div>
                  <h3 className="text-base font-bold text-white flex items-center gap-2">
                    <DollarSign size={17} className="text-emerald-400" />
                    Cobro y Entrega
                  </h3>
                  <p className="text-xs text-[#949ba8] font-mono mt-0.5">
                    {deliveryModalOrder.order_number} · {deliveryModalOrder.client?.name}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setDeliveryModalOrder(null)}
                  className="p-1.5 rounded-lg text-[#949ba8] hover:text-white hover:bg-white/[0.06] cursor-pointer"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="bg-[#0e1014] border border-white/[0.07] p-4 rounded-xl space-y-2 text-xs font-mono">
                <div className="flex justify-between text-[#949ba8]">
                  <span>Total acordado</span>
                  <span className="text-white font-semibold">
                    ${parseFloat(deliveryModalOrder.repair_cost || 0).toLocaleString('es-CL')}
                  </span>
                </div>
                <div className="flex justify-between text-[#949ba8]">
                  <span>Abono previo</span>
                  <span className="text-emerald-400">
                    -${parseFloat(deliveryModalOrder.deposit || 0).toLocaleString('es-CL')}
                  </span>
                </div>
                <div className="flex justify-between border-t border-white/[0.07] pt-2.5 text-sm font-semibold">
                  <span className="text-[#d6dbe3]">Saldo a cobrar</span>
                  <span className="text-[#e0b45a]">
                    ${(parseFloat(deliveryModalOrder.repair_cost || 0) - parseFloat(deliveryModalOrder.deposit || 0)).toLocaleString('es-CL')}
                  </span>
                </div>
              </div>

              <div className="space-y-3">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-[#949ba8] block">Medio de pago del saldo</label>
                  <select
                    value={paymentMethod}
                    onChange={(e) => setPaymentMethod(e.target.value)}
                    className="w-full h-10 bg-[#0c0e12] border border-white/[0.10] rounded-lg px-3 text-sm text-white"
                  >
                    <option value="efectivo">Efectivo</option>
                    <option value="transferencia">Transferencia Electrónica</option>
                    <option value="debito">Tarjeta Débito (POS)</option>
                    <option value="credito">Tarjeta Crédito (POS)</option>
                  </select>
                </div>

                <button
                  type="button"
                  onClick={handleConfirmDelivery}
                  disabled={delivering}
                  className="w-full h-10 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-[#0b0c0f] font-semibold text-xs inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                >
                  <CheckCircle2 size={15} />
                  <span>{delivering ? 'Procesando...' : 'Confirmar Cobro y Entregar'}</span>
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* MODAL CHECKLIST QA OPCIONAL */}
      <AnimatePresence>
        {qaModalOrder && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-xs">
            <motion.div
              initial={{ scale: 0.97, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.97, opacity: 0 }}
              transition={{ duration: 0.15 }}
              className="bg-[#14171d] border border-white/[0.12] p-6 rounded-2xl w-full max-w-md shadow-2xl space-y-5 text-left"
            >
              <div className="flex justify-between items-start border-b border-white/[0.07] pb-4">
                <div>
                  <h3 className="text-base font-bold text-white flex items-center gap-2">
                    <ShieldCheck size={17} className="text-sky-400" />
                    Control de Calidad
                  </h3>
                  <p className="text-xs text-[#949ba8] mt-0.5 font-mono">{qaModalOrder.order_number}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setQaModalOrder(null)}
                  className="p-1.5 rounded-lg text-[#949ba8] hover:text-white hover:bg-white/[0.06] cursor-pointer"
                >
                  <X size={16} />
                </button>
              </div>

              <form onSubmit={handleConfirmQA} className="space-y-4">
                <div className="space-y-1.5 bg-[#0e1014] p-3 border border-white/[0.07] rounded-xl">
                  {[
                    { key: 'hilos_cortados', label: 'Hilos cortados y terminación limpia' },
                    { key: 'sin_manchas', label: 'Sin manchas de tinta o manipulación' },
                    { key: 'curado_temperatura', label: 'Curado y fijado térmico verificado' },
                    { key: 'empaque_correcto', label: 'Empaque y etiqueta listos' },
                  ].map((item) => (
                    <label
                      key={item.key}
                      className="flex items-center gap-2.5 cursor-pointer p-2 hover:bg-white/[0.03] rounded-lg transition-colors"
                    >
                      <input
                        type="checkbox"
                        checked={qaChecklist[item.key]}
                        onChange={(e) => setQaChecklist((prev) => ({ ...prev, [item.key]: e.target.checked }))}
                        className="w-4 h-4 rounded bg-[#0c0e12] border-white/20 text-[#e0b45a]"
                      />
                      <span className="text-xs text-[#d6dbe3]">{item.label}</span>
                    </label>
                  ))}
                </div>

                <input
                  type="text"
                  placeholder="Observación opcional..."
                  value={qaComments}
                  onChange={(e) => setQaComments(e.target.value)}
                  className="w-full h-9 bg-[#0c0e12] border border-white/[0.10] rounded-lg px-3 text-xs text-white"
                />

                <button
                  type="submit"
                  disabled={qaSubmitting}
                  className="w-full h-10 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] disabled:opacity-50 text-[#0b0c0f] font-semibold text-xs cursor-pointer"
                >
                  {qaSubmitting ? 'Guardando...' : 'Aprobar QA y Marcar Listo'}
                </button>
              </form>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  )
}
