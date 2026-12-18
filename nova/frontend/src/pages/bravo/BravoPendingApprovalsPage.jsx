import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Calendar, CheckCircle2, Clock, ExternalLink, Image as ImageIcon,
  MessageCircle, RefreshCw, Search, Send, User, X, XCircle, AlertCircle,
} from 'lucide-react'
import { approveBravoOrder, getBravoInventoryItems, getBravoOrders, rejectBravoOrder } from '../../api/bravo'
import BravoUsedItemsPicker from '../../components/bravo/BravoUsedItemsPicker'
import api from '../../api/client'

function formatClp(value) {
  const num = Number(value || 0)
  if (!Number.isFinite(num) || num <= 0) return '$0'
  return `$${Math.round(num).toLocaleString('es-CL')}`
}

function resolveMediaUrl(url) {
  if (!url) return ''
  return url.startsWith('http') ? url : `${api.defaults.baseURL}${url}`
}

function ApprovalCard({ order, inventoryItems, onApproved, onRejected, onOpenImage }) {
  const navigate = useNavigate()
  const [cost, setCost] = useState(order.repair_cost ? String(Math.round(Number(order.repair_cost))) : '')
  const [deliveryDate, setDeliveryDate] = useState(order.estimated_delivery || '')
  const [note, setNote] = useState('')
  const [usedItems, setUsedItems] = useState([])
  const [sendWhatsApp, setSendWhatsApp] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const [rejectingMode, setRejectingMode] = useState(false)
  const [rejectReason, setRejectReason] = useState('')
  const [notifyRejectWa, setNotifyRejectWa] = useState(false)

  const numericCost = Number(String(cost || '').replace(/[^\d]/g, '') || 0)
  const suggestedDeposit = numericCost > 0 ? Math.round(numericCost * 0.5) : 0
  const isFromWhatsApp = (order.reported_issue || '').includes('WhatsApp') || (order.model || '').includes('WhatsApp')

  const handleApprove = async (e) => {
    e.preventDefault()
    setError('')
    if (!Number.isFinite(numericCost) || numericCost <= 0) {
      setError('Ingresa un valor total válido mayor a $0 para aprobar.')
      return
    }
    setSubmitting(true)
    try {
      const { data } = await approveBravoOrder(order.id, {
        repair_cost: numericCost,
        deposit_suggested: suggestedDeposit,
        estimated_delivery: deliveryDate || null,
        note: note.trim() || null,
        used_items: usedItems.map((it) => ({ item_id: it.item_id, quantity: it.quantity })),
        send_whatsapp: sendWhatsApp,
      })
      window.dispatchEvent(new Event('order_created'))
      onApproved(order, data)
    } catch (err) {
      setError(err.response?.data?.detail || 'No se pudo aprobar la orden.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleReject = async () => {
    setError('')
    setSubmitting(true)
    try {
      const { data } = await rejectBravoOrder(order.id, {
        reason: rejectReason.trim() || null,
        send_whatsapp: notifyRejectWa,
      })
      window.dispatchEvent(new Event('order_created'))
      onRejected(order, data)
    } catch (err) {
      setError(err.response?.data?.detail || 'No se pudo rechazar la solicitud.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <article className="bg-[#14171d] border border-white/[0.08] rounded-2xl overflow-hidden shadow-[inset_0_1px_0_rgba(255,255,255,0.035)] transition-colors hover:border-white/[0.15]">
      <div className="grid grid-cols-1 lg:grid-cols-12">
        {/* Columna izquierda: Resumen completo de la solicitud */}
        <div className="lg:col-span-7 p-5 space-y-4 border-b lg:border-b-0 lg:border-r border-white/[0.07]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-md bg-[#e0b45a]/12 border border-[#e0b45a]/30 text-[#e0b45a] font-mono text-xs font-semibold tracking-wide">
                {order.order_number}
              </span>
              <span className={`px-2 py-0.5 rounded-md text-[11px] font-medium border ${
                isFromWhatsApp
                  ? 'bg-emerald-500/12 border-emerald-400/25 text-emerald-300'
                  : 'bg-sky-500/12 border-sky-400/25 text-sky-300'
              }`}>
                {isFromWhatsApp ? 'WhatsApp' : 'Web'}
              </span>
              {order.print_technique && (
                <span className="px-2 py-0.5 rounded-md text-[11px] font-medium bg-white/[0.05] border border-white/[0.08] text-[#b8bec9] capitalize">
                  {order.print_technique.replace('_', ' ')}
                </span>
              )}
            </div>

            <div className="flex items-center gap-3 text-xs text-zinc-400">
              <span className="inline-flex items-center gap-1 font-mono text-[11px]">
                <Clock size={12} />
                {new Date(order.created_at).toLocaleString('es-CL', {
                  day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
                })}
              </span>
              <button
                type="button"
                onClick={() => navigate(`/bravo/orders/${order.id}`)}
                className="text-[11px] font-semibold text-zinc-400 hover:text-amber-300 inline-flex items-center gap-1 cursor-pointer"
              >
                <span>Ver ficha</span>
                <ExternalLink size={12} />
              </button>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row gap-4">
            {order.design_file_url && (
              <button
                type="button"
                onClick={() => onOpenImage(resolveMediaUrl(order.design_file_url))}
                className="w-full sm:w-28 h-28 shrink-0 rounded-xl overflow-hidden border border-zinc-800 bg-black relative group cursor-pointer focus-visible:outline-2 focus-visible:outline-amber-400"
                title="Ver imagen de diseño en grande"
              >
                <img
                  src={resolveMediaUrl(order.design_file_url)}
                  alt={`Diseño de ${order.order_number}`}
                  className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-200"
                />
                <span className="absolute bottom-1.5 right-1.5 bg-black/80 px-1.5 py-0.5 rounded text-[9px] font-mono text-amber-300 inline-flex items-center gap-1">
                  <ImageIcon size={10} /> Ampliar
                </span>
              </button>
            )}

            <div className="space-y-2 flex-1 min-w-0">
              <div>
                <h3 className="text-base font-bold text-white leading-snug">
                  {order.device_type}
                  {order.model ? <span className="text-zinc-400 font-normal text-sm"> · {order.model}</span> : null}
                </h3>
                {order.brand && order.brand !== 'Personalizado' && (
                  <p className="text-xs text-zinc-400 mt-0.5">{order.brand}</p>
                )}
              </div>

              {Array.isArray(order.items) && order.items.length > 0 && (
                <div className="bg-zinc-900/80 border border-amber-500/20 rounded-xl p-3 space-y-1.5">
                  <p className="text-[10px] font-mono uppercase tracking-wider text-amber-300 font-bold">
                    Objetos en esta orden ({order.items.length})
                  </p>
                  <ul className="space-y-1">
                    {order.items.map((item) => (
                      <li key={item.id} className="text-xs text-zinc-200 flex items-start justify-between gap-2">
                        <span>
                          <strong className="text-white">{item.product_name}</strong>
                          {item.variant ? <span className="text-zinc-400"> — {item.variant}</span> : null}
                        </span>
                        <span className="font-mono text-amber-300 font-bold shrink-0">× {item.quantity}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="text-xs text-zinc-300 whitespace-pre-line bg-zinc-900/70 border border-zinc-800/80 rounded-xl p-3 leading-relaxed">
                {order.reported_issue}
              </p>

              <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 pt-1 text-xs text-zinc-300">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <User size={13} className="text-zinc-500" />
                  {order.client?.name || 'Cliente sin nombre'}
                </span>
                {order.client?.phone && (
                  <span className="inline-flex items-center gap-1.5 font-mono text-zinc-400">
                    <MessageCircle size={13} className="text-emerald-400" />
                    {order.client.phone}
                  </span>
                )}
                <span className="inline-flex items-center gap-1.5 font-mono text-zinc-400">
                  <Calendar size={13} className="text-amber-400" />
                  Entrega solicitada: {order.estimated_delivery
                    ? new Date(`${order.estimated_delivery}T00:00:00`).toLocaleDateString('es-CL')
                    : 'Por definir'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Columna derecha: Aprobación y envío de costos en 10 segundos */}
        <div className="lg:col-span-5 p-5 bg-[#0f1116] flex flex-col justify-between">
          {!rejectingMode ? (
            <form onSubmit={handleApprove} className="space-y-3.5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-mono uppercase tracking-wider text-zinc-400 mb-1">
                    Valor Total (CLP) *
                  </label>
                  <input
                    type="text"
                    inputMode="numeric"
                    required
                    value={cost}
                    onChange={(e) => setCost(e.target.value.replace(/[^\d.]/g, ''))}
                    placeholder="Ej: 18000"
                    className="w-full bg-zinc-950 border border-zinc-700 focus:border-amber-400 rounded-xl px-3.5 py-2 text-sm font-mono font-bold text-white focus:outline-none"
                  />
                  {suggestedDeposit > 0 && (
                    <p className="text-[11px] text-amber-300/90 font-mono mt-1">
                      Abono 50%: {formatClp(suggestedDeposit)}
                    </p>
                  )}
                </div>

                <div>
                  <label className="block text-[11px] font-mono uppercase tracking-wider text-zinc-400 mb-1">
                    Fecha de Entrega
                  </label>
                  <input
                    type="date"
                    value={deliveryDate}
                    onChange={(e) => setDeliveryDate(e.target.value)}
                    className="w-full bg-zinc-950 border border-zinc-700 focus:border-amber-400 rounded-xl px-3 py-2 text-sm text-white focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-mono uppercase tracking-wider text-zinc-400 mb-1">
                  Nota / datos de pago para el cliente (opcional)
                </label>
                <input
                  type="text"
                  maxLength={500}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Ej: Incluye prenda + DTF. Datos transferencia BancoEstado..."
                  className="w-full bg-zinc-950 border border-zinc-700 focus:border-amber-400 rounded-xl px-3.5 py-2 text-xs text-white placeholder:text-zinc-600 focus:outline-none"
                />
              </div>

              <BravoUsedItemsPicker
                inventoryItems={inventoryItems}
                value={usedItems}
                onChange={setUsedItems}
                compact
              />

              <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={sendWhatsApp}
                  onChange={(e) => setSendWhatsApp(e.target.checked)}
                  className="rounded border-zinc-600 bg-zinc-950 text-amber-400 focus:ring-amber-400"
                />
                <span>Enviar valor total y abono 50% por WhatsApp al aprobar</span>
              </label>

              {error && (
                <div className="p-2.5 rounded-xl bg-rose-950/60 border border-rose-500/40 text-rose-300 text-xs flex items-center gap-2">
                  <AlertCircle size={14} className="shrink-0" />
                  <span>{error}</span>
                </div>
              )}

              <div className="flex items-center gap-2.5 pt-1">
                <button
                  type="submit"
                  disabled={submitting}
                  className="flex-1 h-10 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] disabled:opacity-50 text-[#0b0c0f] font-semibold text-xs inline-flex items-center justify-center gap-2 shadow-[inset_0_1px_0_rgba(255,255,255,0.35)] transition-colors cursor-pointer"
                >
                  <Send size={14} />
                  <span>{submitting ? 'Aprobando...' : 'Aprobar y Enviar Costo'}</span>
                </button>

                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => { setError(''); setRejectingMode(true) }}
                  className="h-10 px-3.5 rounded-lg bg-white/[0.04] hover:bg-rose-500/15 border border-white/[0.10] hover:border-rose-400/40 text-[#b8bec9] hover:text-rose-300 font-medium text-xs inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                >
                  <XCircle size={14} />
                  <span>Rechazar</span>
                </button>
              </div>
            </form>
          ) : (
            <div className="space-y-3">
              <p className="text-xs font-bold text-rose-300">
                ¿Rechazar y cancelar la solicitud {order.order_number}?
              </p>
              <input
                type="text"
                maxLength={350}
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Motivo (ej: sin stock de talla solicitada, fecha imposible...)"
                className="w-full bg-zinc-950 border border-zinc-700 focus:border-rose-400 rounded-xl px-3.5 py-2 text-xs text-white placeholder:text-zinc-600 focus:outline-none"
              />
              <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={notifyRejectWa}
                  onChange={(e) => setNotifyRejectWa(e.target.checked)}
                  className="rounded border-zinc-600 bg-zinc-950 text-rose-400"
                />
                <span>Avisar al cliente por WhatsApp</span>
              </label>

              {error && (
                <div className="p-2.5 rounded-xl bg-rose-950/60 border border-rose-500/40 text-rose-300 text-xs">
                  {error}
                </div>
              )}

              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleReject}
                  className="flex-1 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 disabled:opacity-50 text-white font-bold text-xs uppercase tracking-wider cursor-pointer"
                >
                  {submitting ? 'Rechazando...' : 'Confirmar Rechazo'}
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => setRejectingMode(false)}
                  className="px-3.5 py-2 rounded-xl bg-zinc-900 border border-zinc-700 text-zinc-300 text-xs font-semibold cursor-pointer"
                >
                  Volver
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </article>
  )
}

export default function BravoPendingApprovalsPage() {
  const [orders, setOrders] = useState([])
  const [inventoryItems, setInventoryItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [feedback, setFeedback] = useState(null)
  const [lightboxUrl, setLightboxUrl] = useState('')

  const fetchPending = async (showLoader = true) => {
    if (showLoader) setLoading(true)
    try {
      const [ordersRes, invRes] = await Promise.all([
        getBravoOrders({ status: 'pendiente', limit: 100 }),
        getBravoInventoryItems({ limit: 200 }).catch(() => ({ data: [] })),
      ])
      setOrders(ordersRes.data || [])
      setInventoryItems(invRes.data || [])
    } catch (err) {
      console.error('Error cargando órdenes pendientes de aprobación:', err)
    } finally {
      if (showLoader) setLoading(false)
    }
  }

  useEffect(() => {
    fetchPending()
  }, [])

  const handleApproved = (order, res) => {
    setOrders((prev) => prev.filter((item) => item.id !== order.id))
    // Refrescar stock disponible tras descuento atómico de insumos
    getBravoInventoryItems({ limit: 200 })
      .then((invRes) => setInventoryItems(invRes.data || []))
      .catch(() => {})
    setFeedback({
      type: res.whatsapp_sent ? 'success' : 'warning',
      title: `Orden ${order.order_number} aprobada (${formatClp(res.order?.repair_cost)})`,
      detail: res.whatsapp_sent
        ? 'Cotización enviada automáticamente al WhatsApp del cliente. La orden ya pasó al tablero del taller.'
        : (res.whatsapp_error || 'Aprobada en el sistema, pero el puente local de WhatsApp no estaba conectado.'),
      fallbackUrl: !res.whatsapp_sent ? res.whatsapp_fallback_url : '',
    })
  }

  const handleRejected = (order, res) => {
    setOrders((prev) => prev.filter((item) => item.id !== order.id))
    setFeedback({
      type: 'info',
      title: `Solicitud ${order.order_number} rechazada`,
      detail: res.whatsapp_sent
        ? 'Se notificó al cliente por WhatsApp y la solicitud quedó cancelada.'
        : 'La solicitud fue archivada como cancelada.',
      fallbackUrl: '',
    })
  }

  const filteredOrders = orders.filter((o) => {
    if (!search.trim()) return true
    const term = search.toLowerCase()
    return (
      (o.order_number || '').toLowerCase().includes(term) ||
      (o.client?.name || '').toLowerCase().includes(term) ||
      (o.client?.phone || '').toLowerCase().includes(term) ||
      (o.device_type || '').toLowerCase().includes(term) ||
      (o.reported_issue || '').toLowerCase().includes(term)
    )
  })

  return (
    <div className="max-w-[1360px] mx-auto space-y-6 pb-12 text-left">
      <header className="pb-5 border-b border-white/[0.07] flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs text-[#949ba8]">
            <span className="inline-flex items-center gap-1.5 font-medium text-[#e0b45a]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#e0b45a]" />
              Bandeja de Revisión
            </span>
            <span className="text-white/15">·</span>
            <span className="font-mono">
              {orders.length} pendiente{orders.length === 1 ? '' : 's'}
            </span>
          </div>
          <h1 className="text-2xl font-bold text-[#f3f4f6] tracking-tight">
            Órdenes Por Aprobar
          </h1>
          <p className="text-xs text-[#8e95a2] max-w-2xl">
            Los pedidos de WhatsApp y la web llegan aquí separados del taller. Define el precio, asigna insumos de stock y aprueba para enviar el costo al cliente.
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <div className="relative">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6e7684]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar cliente, orden..."
              className="h-9 bg-[#14171d] border border-white/[0.08] rounded-lg pl-9 pr-3 text-xs text-white placeholder:text-[#6e7684] w-56"
            />
          </div>
          <button
            type="button"
            onClick={() => fetchPending(false)}
            className="h-9 w-9 rounded-lg bg-[#14171d] border border-white/[0.08] hover:border-white/[0.15] text-[#949ba8] hover:text-white inline-flex items-center justify-center cursor-pointer"
            title="Actualizar bandeja"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>
      </header>

      {feedback && (
        <div
          className={`p-4 rounded-2xl border flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
            feedback.type === 'success'
              ? 'bg-emerald-950/40 border-emerald-500/40 text-emerald-200'
              : feedback.type === 'warning'
                ? 'bg-amber-950/40 border-amber-500/40 text-amber-200'
                : 'bg-zinc-900 border-zinc-700 text-zinc-200'
          }`}
        >
          <div className="space-y-0.5">
            <p className="text-sm font-bold">{feedback.title}</p>
            <p className="text-xs opacity-90">{feedback.detail}</p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {feedback.fallbackUrl && (
              <a
                href={feedback.fallbackUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-black font-bold text-xs inline-flex items-center gap-1.5"
              >
                <MessageCircle size={14} />
                <span>Enviar manualmente por WhatsApp</span>
              </a>
            )}
            <button
              type="button"
              onClick={() => setFeedback(null)}
              className="p-1.5 rounded-lg hover:bg-white/10 cursor-pointer"
              aria-label="Cerrar aviso"
            >
              <X size={15} />
            </button>
          </div>
        </div>
      )}

      {loading ? (
        <div className="space-y-4">
          {[1, 2].map((idx) => (
            <div key={idx} className="h-52 rounded-2xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
          ))}
        </div>
      ) : filteredOrders.length === 0 ? (
        <div className="bg-zinc-950/60 border border-dashed border-zinc-800 rounded-2xl py-16 px-6 text-center space-y-2">
          <CheckCircle2 size={34} className="mx-auto text-emerald-400" />
          <h2 className="text-base font-bold text-white">No hay órdenes pendientes de aprobación</h2>
          <p className="text-xs text-zinc-400 max-w-md mx-auto">
            Cuando un cliente agende un pedido nuevo por WhatsApp o por la web, aparecerá aquí listo para cotizar y aprobar.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredOrders.map((order) => (
            <ApprovalCard
              key={order.id}
              order={order}
              inventoryItems={inventoryItems}
              onApproved={handleApproved}
              onRejected={handleRejected}
              onOpenImage={(url) => setLightboxUrl(url)}
            />
          ))}
        </div>
      )}

      {lightboxUrl && (
        <div
          className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setLightboxUrl('')}
        >
          <div className="relative max-w-3xl max-h-[85vh]" onClick={(e) => e.stopPropagation()}>
            <button
              type="button"
              onClick={() => setLightboxUrl('')}
              className="absolute -top-3 -right-3 p-2 rounded-full bg-zinc-900 border border-zinc-700 text-white hover:bg-zinc-800 cursor-pointer"
              aria-label="Cerrar imagen"
            >
              <X size={16} />
            </button>
            <img
              src={lightboxUrl}
              alt="Imagen de diseño enviada por el cliente"
              className="max-w-full max-h-[82vh] rounded-2xl border border-zinc-700 object-contain bg-black"
            />
          </div>
        </div>
      )}
    </div>
  )
}
