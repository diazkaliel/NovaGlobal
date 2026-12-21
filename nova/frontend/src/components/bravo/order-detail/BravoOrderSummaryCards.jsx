import { User, Phone, Mail, MapPin, CreditCard, Check, MessageCircle } from 'lucide-react'
import { STATUS_CONFIG_BRAVO, STATUS_LABELS_BRAVO } from '../../../utils/bravoStatusConfig'
import { getWhatsAppLink } from '../../../utils/whatsapp'

const fieldInput =
  'w-full h-9 bg-[#0c0e12] border border-white/[0.1] hover:border-white/[0.18] focus:border-[#e0b45a]/65 rounded-lg px-3 text-xs text-[#f3f4f6] transition-colors'

export default function BravoOrderSummaryCards({
  repair,
  client,
  isAdmin,
  isEditing,
  formData,
  setFormData,
  onStatusChange,
}) {
  const balance = Number(repair.repair_cost || 0) - Number(repair.deposit || 0)
  const activeCfg = STATUS_CONFIG_BRAVO[repair.status] ?? STATUS_CONFIG_BRAVO.recibido

  return (
    <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      {/* 1. Datos del Cliente */}
      <div className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 flex flex-col justify-between">
        <div>
          <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 mb-4 flex items-center gap-2">
            <User size={14} className="text-[#e0b45a]" />
            <span>Datos del Cliente</span>
          </h2>

          {isEditing ? (
            <div className="space-y-3">
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">Nombre</label>
                <input
                  value={formData.client_name}
                  onChange={(e) => setFormData({ ...formData, client_name: e.target.value })}
                  className={fieldInput}
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Teléfono / WhatsApp
                </label>
                <input
                  value={formData.client_phone}
                  onChange={(e) => setFormData({ ...formData, client_phone: e.target.value })}
                  className={`${fieldInput} font-mono`}
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Correo electrónico
                </label>
                <input
                  type="email"
                  value={formData.client_email}
                  onChange={(e) => setFormData({ ...formData, client_email: e.target.value })}
                  className={fieldInput}
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Ciudad / Comuna
                </label>
                <input
                  value={formData.client_city}
                  onChange={(e) => setFormData({ ...formData, client_city: e.target.value })}
                  className={fieldInput}
                />
              </div>
            </div>
          ) : client ? (
            <div className="space-y-2">
              <div className="flex items-center gap-2.5 px-3 py-2 bg-[#0f1116] border border-white/[0.06] rounded-lg">
                <User size={13} className="text-[#e0b45a] shrink-0" />
                <span className="text-xs font-semibold text-[#f3f4f6] truncate">{client.name}</span>
              </div>

              <div className="flex items-center justify-between gap-2 px-3 py-2 bg-[#0f1116] border border-white/[0.06] rounded-lg">
                <div className="flex items-center gap-2.5 min-w-0">
                  <Phone size={13} className="text-[#7c8492] shrink-0" />
                  <span className="text-xs text-[#c7cdd8] truncate font-mono">
                    {client.phone || 'Sin teléfono'}
                  </span>
                </div>
                {client.phone && (
                  <a
                    href={getWhatsAppLink(
                      client.phone,
                      `Hola ${client.name || ''}, te contactamos de Personalizaciones Bravo por tu pedido #${repair.order_number}.`
                    )}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-2 py-1 rounded-md bg-emerald-500/12 hover:bg-emerald-500/20 text-emerald-300 border border-emerald-500/25 text-[11px] font-medium inline-flex items-center gap-1 shrink-0 transition-colors"
                  >
                    <MessageCircle size={11} />
                    <span>Abrir</span>
                  </a>
                )}
              </div>

              {client.email && (
                <div className="flex items-center gap-2.5 px-3 py-2 bg-[#0f1116] border border-white/[0.06] rounded-lg">
                  <Mail size={13} className="text-[#7c8492] shrink-0" />
                  <span className="text-xs text-[#c7cdd8] truncate font-mono">{client.email}</span>
                </div>
              )}

              {client.city && (
                <div className="flex items-center gap-2.5 px-3 py-2 bg-[#0f1116] border border-white/[0.06] rounded-lg">
                  <MapPin size={13} className="text-[#7c8492] shrink-0" />
                  <span className="text-xs text-[#c7cdd8] truncate">{client.city}</span>
                </div>
              )}

              {client.phone && (
                <a
                  href={getWhatsAppLink(
                    client.phone,
                    `Hola ${client.name || ''}, te contactamos de Personalizaciones Bravo por tu pedido #${repair.order_number} (${repair.device_type || ''} ${repair.brand || ''}). Estado actual: ${STATUS_LABELS_BRAVO[repair.status] || repair.status}.`
                  )}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="w-full mt-2 h-9 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs rounded-lg inline-flex items-center justify-center gap-2 transition-colors"
                >
                  <MessageCircle size={14} />
                  <span>Chatear por WhatsApp</span>
                </a>
              )}
            </div>
          ) : (
            <p className="text-xs text-[#7c8492] text-center py-6 bg-[#0f1116] border border-dashed border-white/[0.08] rounded-lg">
              No hay cliente registrado
            </p>
          )}
        </div>
      </div>

      {/* 2. Control de Estado */}
      <div className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 flex flex-col justify-between">
        <div>
          <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 mb-4 flex items-center gap-2">
            <span
              className="w-2 h-2 rounded-full shrink-0"
              style={{ backgroundColor: activeCfg.dot }}
            />
            <span>Control de Estado</span>
          </h2>

          <div className="grid grid-cols-2 gap-1.5">
            {Object.keys(STATUS_CONFIG_BRAVO).map((st) => {
              const isCurrent = repair.status === st
              const cfg = STATUS_CONFIG_BRAVO[st]
              return (
                <button
                  key={st}
                  type="button"
                  onClick={() => onStatusChange(st)}
                  disabled={isCurrent || (st === 'cancelado' && !isAdmin)}
                  className={`text-left py-2 px-2.5 rounded-lg border text-[11px] font-medium transition-colors flex items-center justify-between gap-1.5 cursor-pointer disabled:cursor-default ${
                    isCurrent
                      ? 'bg-[#e0b45a]/14 border-[#e0b45a]/45 text-[#f9e6ba] font-semibold'
                      : 'bg-[#0f1116] border-white/[0.06] text-[#949ba8] hover:border-white/[0.16] hover:text-[#f3f4f6] disabled:opacity-35'
                  }`}
                >
                  <span className="flex items-center gap-1.5 truncate">
                    <span
                      className="w-1.5 h-1.5 rounded-full shrink-0"
                      style={{ backgroundColor: cfg.dot }}
                    />
                    <span className="truncate">{cfg.label}</span>
                  </span>
                  {isCurrent && <Check size={12} className="text-[#e0b45a] shrink-0" />}
                </button>
              )
            })}
          </div>
        </div>
      </div>

      {/* 3. Pagos y Presupuesto */}
      <div className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 flex flex-col justify-between">
        <div>
          <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 mb-4 flex items-center gap-2">
            <CreditCard size={14} className="text-[#e0b45a]" />
            <span>Pagos y Presupuesto</span>
          </h2>

          {isEditing ? (
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Precio final (CLP)
                </label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={formData.repair_cost}
                  onChange={(e) => setFormData({ ...formData, repair_cost: e.target.value })}
                  className={`${fieldInput} font-mono tabular-nums`}
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Abono inicial (CLP)
                </label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={formData.deposit}
                  onChange={(e) => setFormData({ ...formData, deposit: e.target.value })}
                  className={`${fieldInput} font-mono tabular-nums`}
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Método abono
                </label>
                <select
                  value={formData.deposit_payment_method}
                  onChange={(e) =>
                    setFormData({ ...formData, deposit_payment_method: e.target.value })
                  }
                  className={fieldInput}
                >
                  <option value="efectivo">Efectivo</option>
                  <option value="debito">Débito (POS)</option>
                  <option value="transferencia">Transferencia</option>
                  <option value="credito">Crédito</option>
                </select>
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1 block">
                  Método final
                </label>
                <select
                  value={formData.final_payment_method}
                  onChange={(e) =>
                    setFormData({ ...formData, final_payment_method: e.target.value })
                  }
                  className={fieldInput}
                >
                  <option value="efectivo">Efectivo</option>
                  <option value="debito">Débito (POS)</option>
                  <option value="transferencia">Transferencia</option>
                  <option value="credito">Crédito</option>
                </select>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex justify-between items-center border-b border-white/[0.06] pb-2 text-xs">
                <span className="text-[#949ba8]">Valor total</span>
                <span className="font-semibold font-mono tabular-nums text-[#f3f4f6]">
                  ${Number(repair.repair_cost || 0).toLocaleString('es-CL')}
                </span>
              </div>

              <div className="flex justify-between items-center border-b border-white/[0.06] pb-2 text-xs">
                <span className="text-[#949ba8]">Abono registrado</span>
                <div className="text-right">
                  <span className="font-semibold font-mono tabular-nums text-[#f3f4f6]">
                    ${Number(repair.deposit || 0).toLocaleString('es-CL')}
                  </span>
                  {Number(repair.deposit || 0) > 0 && (
                    <span className="text-[10px] text-[#e0b45a] block capitalize">
                      {repair.deposit_payment_method || 'efectivo'}
                    </span>
                  )}
                </div>
              </div>

              {balance > 0 ? (
                <div className="py-3 px-4 rounded-xl bg-[#e0b45a]/[0.07] border border-[#e0b45a]/30 text-center">
                  <p className="text-[11px] font-medium text-[#f2cf82]">Saldo pendiente</p>
                  <p className="text-lg font-bold font-mono tabular-nums text-[#e0b45a] mt-0.5">
                    ${balance.toLocaleString('es-CL')}
                  </p>
                </div>
              ) : (
                <div className="py-3 px-4 rounded-xl bg-emerald-500/[0.08] border border-emerald-500/30 text-center">
                  <p className="text-[11px] font-medium text-emerald-300">Totalmente pagado</p>
                  <p className="text-lg font-bold font-mono tabular-nums text-emerald-400 mt-0.5">
                    $0
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
