import { ShieldCheck, GitBranch, History, MessageSquare } from 'lucide-react'
import { STATUS_CONFIG_BRAVO } from '../../../utils/bravoStatusConfig'

export default function BravoOrderSidebar({
  repair,
  qaApprovedRecord,
  history,
  onOpenQA,
  onOpenSplit,
  onOpenChat,
}) {
  return (
    <aside className="space-y-5">
      {/* Auditoría de Calidad (QA) */}
      <section className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-2 border-b border-white/[0.07] pb-3">
          <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider flex items-center gap-2">
            <ShieldCheck size={14} className="text-[#e0b45a]" />
            <span>Control de Calidad</span>
          </h2>
          {qaApprovedRecord?.passed ? (
            <span className="px-2 py-0.5 rounded-md bg-emerald-500/12 border border-emerald-500/25 text-emerald-300 text-[11px] font-medium">
              Aprobado
            </span>
          ) : (
            <span className="px-2 py-0.5 rounded-md bg-[#e0b45a]/12 border border-[#e0b45a]/30 text-[#f2cf82] text-[11px] font-medium">
              Pendiente
            </span>
          )}
        </div>

        {qaApprovedRecord ? (
          <div className="space-y-2.5 text-xs">
            <p className="text-[#949ba8] leading-relaxed">
              Inspección física registrada para esta orden.
            </p>
            <div className="p-3 bg-emerald-500/[0.06] border border-emerald-500/25 rounded-lg text-[11px] space-y-1.5">
              <div className="flex justify-between">
                <span className="text-emerald-300 font-medium">Resultado</span>
                <span className="text-emerald-300 font-semibold">
                  {qaApprovedRecord.passed ? 'Aprobado' : 'En revisión'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#949ba8]">Fecha</span>
                <span className="text-[#d6dbe3] font-mono">
                  {new Date(qaApprovedRecord.inspected_at).toLocaleString('es-CL')}
                </span>
              </div>
              {qaApprovedRecord.comments && (
                <p className="text-[#c7cdd8] italic pt-1 border-t border-white/[0.06]">
                  &ldquo;{qaApprovedRecord.comments}&rdquo;
                </p>
              )}
            </div>
          </div>
        ) : (
          <p className="text-xs text-[#949ba8] leading-relaxed">
            La orden requiere aprobar la revisión física antes de marcarse como Lista para entrega.
          </p>
        )}

        <button
          type="button"
          onClick={onOpenQA}
          className="w-full h-9 rounded-lg bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.09] hover:border-[#e0b45a]/40 text-xs font-medium text-[#f3f4f6] transition-colors cursor-pointer"
        >
          {qaApprovedRecord ? 'Ver o editar checklist QA' : 'Realizar auditoría QA'}
        </button>
      </section>

      {/* División de entregas parciales */}
      {!repair.is_split_child && (
        <section className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 space-y-3">
          <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 flex items-center gap-2">
            <GitBranch size={14} className="text-[#e0b45a]" />
            <span>Entregas Parciales</span>
          </h2>
          <p className="text-xs text-[#949ba8] leading-relaxed">
            ¿Necesitas despachar una parte de este lote antes? Divide la orden de forma atómica.
          </p>
          <button
            type="button"
            onClick={onOpenSplit}
            className="w-full h-9 rounded-lg bg-[#0f1116] hover:bg-[#191d25] border border-white/[0.09] hover:border-[#e0b45a]/40 text-xs font-medium text-[#f3f4f6] transition-colors cursor-pointer"
          >
            Dividir para entrega parcial
          </button>
        </section>
      )}

      {/* Historial de estados */}
      <details className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 text-left group">
        <summary className="cursor-pointer font-semibold text-xs text-[#f3f4f6] uppercase tracking-wider flex items-center gap-2 list-none">
          <History size={14} className="text-[#e0b45a]" />
          <span>Historial de estados ({history.length})</span>
        </summary>
        {history.length === 0 ? (
          <p className="text-xs text-[#7c8492] mt-3">Sin cambios registrados.</p>
        ) : (
          <ol className="mt-4 space-y-3.5">
            {[...history]
              .sort((left, right) => left.id - right.id)
              .map((entry) => (
                <li key={entry.id} className="border-l-2 border-white/[0.12] pl-3 text-xs">
                  <p className="font-semibold text-[#f3f4f6]">
                    {STATUS_CONFIG_BRAVO[entry.new_status]?.label || entry.new_status}
                  </p>
                  <time
                    className="text-[11px] text-[#7c8492] font-mono block mt-0.5"
                    dateTime={entry.changed_at}
                  >
                    {new Date(entry.changed_at).toLocaleString('es-CL')}
                  </time>
                  {entry.note && <p className="text-[#949ba8] mt-1">{entry.note}</p>}
                </li>
              ))}
          </ol>
        )}
      </details>

      {/* Acceso directo al chat centralizado */}
      <section className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 space-y-3">
        <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 flex items-center gap-2">
          <MessageSquare size={14} className="text-[#e0b45a]" />
          <span>Conversación con Cliente</span>
        </h2>
        <p className="text-xs text-[#949ba8] leading-relaxed">
          Revisa el historial de mensajes y seguimiento directo con el cliente.
        </p>
        <button
          type="button"
          onClick={onOpenChat}
          className="w-full h-9 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
        >
          <MessageSquare size={14} />
          <span>Abrir chat del cliente</span>
        </button>
      </section>
    </aside>
  )
}
