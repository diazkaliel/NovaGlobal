import { Palette, Calendar, Upload, Download, Wrench, Eye } from 'lucide-react'
import api from '../../../api/client'

const inputClass =
  'w-full bg-[#0c0e12] border border-white/[0.1] hover:border-white/[0.18] focus:border-[#e0b45a]/65 rounded-lg px-3.5 py-2 text-xs text-[#f3f4f6] placeholder-[#646b78] transition-colors'

export default function BravoOrderProjectSpec({
  repair,
  hasCatalogItems,
  isEditing,
  formData,
  setFormData,
  uploadingDesign,
  onDesignUpload,
  onDownloadFile,
  onOpenLightbox,
  brandKits,
  copiedColor,
  onCopyColor,
  inventoryItems,
  selectedSupply,
  setSelectedSupply,
  supplyQuantity,
  setSupplyQuantity,
  addingSupply,
  onAddSupply,
}) {
  const consumedMaterials = repair.materials || repair.usage_records || []

  return (
    <div className="md:col-span-2 space-y-5">
      {/* Artículos múltiples del catálogo si existen */}
      {hasCatalogItems && (
        <section
          className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5"
          aria-label="Productos de la orden"
        >
          <div className="flex items-baseline justify-between border-b border-white/[0.07] pb-3 mb-3 gap-3">
            <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider">
              Artículos de esta orden
            </h2>
            <span className="text-xs font-mono text-[#949ba8] tabular-nums">
              {repair.items.reduce((count, line) => count + line.quantity, 0)} unidades
            </span>
          </div>

          <ol className="divide-y divide-white/[0.06]">
            {repair.items.map((line, position) => (
              <li key={line.id} className="py-3 flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <span className="text-[11px] font-mono text-[#e0b45a]">
                    LÍNEA {String(position + 1).padStart(2, '0')}
                  </span>
                  <h3 className="text-sm font-semibold text-[#f3f4f6] mt-0.5">{line.product_name}</h3>
                  <p className="text-xs text-[#949ba8] mt-0.5 font-mono tabular-nums">
                    {line.variant || 'Sin variante'} · {line.quantity} × $
                    {Number(line.unit_price).toLocaleString('es-CL')}
                  </p>
                </div>
                <strong className="text-sm font-mono tabular-nums whitespace-nowrap text-[#f3f4f6]">
                  ${Number(line.line_total).toLocaleString('es-CL')}
                </strong>
              </li>
            ))}
          </ol>

          <div className="border-t border-white/[0.07] pt-3.5 mt-2 flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#949ba8]">Referencia de catálogo</span>
            <strong className="text-base font-mono tabular-nums text-[#e0b45a]">
              $
              {repair.items
                .reduce((sum, line) => sum + Number(line.line_total), 0)
                .toLocaleString('es-CL')}
            </strong>
          </div>
          <p className="text-[11px] text-[#7c8492] mt-2">
            Los artículos reflejan el detalle cotizado; el descuento de insumos se registra en la sección inferior.
          </p>
        </section>
      )}

      {/* Especificación del Proyecto y Ficha Técnica */}
      <section className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 sm:p-6">
        <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 mb-4 flex items-center gap-2">
          <Palette size={15} className="text-[#e0b45a]" />
          <span>Especificación del Proyecto</span>
        </h2>

        {isEditing ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                  Tipo de producto
                </label>
                <input
                  value={formData.device_type}
                  onChange={(e) => setFormData({ ...formData, device_type: e.target.value })}
                  className={inputClass}
                  placeholder="Polera, Tazón..."
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                  Color / Base
                </label>
                <input
                  value={formData.brand}
                  onChange={(e) => setFormData({ ...formData, brand: e.target.value })}
                  className={inputClass}
                  placeholder="Negra, Cerámica..."
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                  Modelo / Talla
                </label>
                <input
                  value={formData.model}
                  onChange={(e) => setFormData({ ...formData, model: e.target.value })}
                  className={inputClass}
                  placeholder="Talla L, Mágica..."
                />
              </div>
            </div>

            <div>
              <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                Especificaciones / Detalles del diseño
              </label>
              <textarea
                value={formData.reported_issue}
                onChange={(e) => setFormData({ ...formData, reported_issue: e.target.value })}
                className={`${inputClass} min-h-[90px]`}
                placeholder="Sublimado frontal con logo corporativo de 15x15 cm..."
              />
            </div>

            <div>
              <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                Referencia de diseño (URL)
              </label>
              <input
                value={formData.design_reference}
                onChange={(e) => setFormData({ ...formData, design_reference: e.target.value })}
                placeholder="https://..."
                className={inputClass}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                  Fecha entrega estimada
                </label>
                <input
                  type="date"
                  value={formData.estimated_delivery}
                  onChange={(e) => setFormData({ ...formData, estimated_delivery: e.target.value })}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                  Accesorios / Embalaje
                </label>
                <input
                  value={formData.accessories}
                  onChange={(e) => setFormData({ ...formData, accessories: e.target.value })}
                  className={inputClass}
                  placeholder="Entrega con caja de regalo..."
                />
              </div>
            </div>

            {/* Ficha Técnica en modo edición */}
            <div className="border-t border-white/[0.07] pt-4 space-y-4">
              <h3 className="text-xs font-semibold text-[#f3f4f6]">Ficha técnica de estampado</h3>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                    Técnica
                  </label>
                  <select
                    value={formData.print_technique}
                    onChange={(e) => setFormData({ ...formData, print_technique: e.target.value })}
                    className={inputClass}
                  >
                    <option value="">Sin registrar</option>
                    <option value="otro">Otro proceso</option>
                    <option value="vinilo">Vinilo Textil</option>
                    <option value="sublimacion">Sublimación</option>
                    <option value="dtf_textil">DTF Textil</option>
                    <option value="dtf_uv">DTF UV</option>
                    <option value="serigrafia">Serigrafía</option>
                  </select>
                </div>
                <div>
                  <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                    Ubicación
                  </label>
                  <input
                    value={formData.print_location}
                    onChange={(e) => setFormData({ ...formData, print_location: e.target.value })}
                    className={inputClass}
                    placeholder="Pecho, Espalda..."
                  />
                </div>
                <div>
                  <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                    Dimensiones
                  </label>
                  <input
                    value={formData.print_dimensions}
                    onChange={(e) => setFormData({ ...formData, print_dimensions: e.target.value })}
                    className={inputClass}
                    placeholder="15x15 cm..."
                  />
                </div>
              </div>

              <div>
                <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
                  Boceto del diseño
                </label>
                <div className="flex items-center gap-3 flex-wrap">
                  <label className="h-9 px-3.5 inline-flex items-center gap-2 border border-white/[0.1] rounded-lg bg-[#0f1116] hover:bg-[#191d25] cursor-pointer text-xs font-medium text-[#f3f4f6] transition-colors">
                    <Upload size={14} className="text-[#e0b45a]" />
                    <span>{uploadingDesign ? 'Subiendo boceto...' : 'Subir / cambiar boceto'}</span>
                    <input
                      type="file"
                      accept="image/*"
                      onChange={onDesignUpload}
                      disabled={uploadingDesign}
                      className="hidden"
                    />
                  </label>

                  {formData.design_file_url && (
                    <div className="flex items-center gap-2.5 bg-[#0f1116] border border-white/[0.08] rounded-lg p-1.5 pr-3">
                      <img
                        src={
                          formData.design_file_url.startsWith('http')
                            ? formData.design_file_url
                            : `${api.defaults.baseURL}${formData.design_file_url}`
                        }
                        alt="Boceto cargado"
                        className="w-9 h-9 object-cover rounded border border-white/[0.08]"
                      />
                      <span className="text-xs text-emerald-400 font-medium">Boceto cargado</span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <p className="text-[11px] text-[#7c8492]">Producto</p>
                <p className="text-sm font-semibold text-[#f3f4f6] mt-0.5 capitalize">
                  {repair.device_type || '—'}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-[#7c8492]">Color / Base</p>
                <p className="text-sm font-semibold text-[#f3f4f6] mt-0.5 capitalize">
                  {repair.brand || '—'}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-[#7c8492]">Talla / Variante</p>
                <p className="text-sm font-semibold text-[#f3f4f6] mt-0.5 uppercase">
                  {repair.model || '—'}
                </p>
              </div>
            </div>

            <div>
              <p className="text-[11px] text-[#7c8492] mb-1.5">Detalles del pedido</p>
              <div className="text-xs text-[#e5e7eb] leading-relaxed bg-[#0f1116] border border-white/[0.07] p-3.5 rounded-lg whitespace-pre-wrap">
                {repair.reported_issue || 'Sin especificaciones añadidas'}
              </div>
            </div>

            {repair.design_reference && /^https?:\/\//i.test(repair.design_reference) && (
              <a
                href={repair.design_reference}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex text-xs text-[#e0b45a] hover:text-[#f2cf82] underline underline-offset-2 break-all"
              >
                Abrir referencia externa de diseño
              </a>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1">
              <div>
                <p className="text-[11px] text-[#7c8492]">Accesorios / Embalaje</p>
                <p className="text-xs font-medium text-[#d6dbe3] mt-0.5">
                  {repair.accessories || 'Ninguno especificado'}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-[#7c8492]">Fecha de entrega estimada</p>
                <p className="text-xs font-medium text-[#d6dbe3] mt-0.5 inline-flex items-center gap-1.5">
                  <Calendar size={13} className="text-[#e0b45a]" />
                  <span>
                    {repair.estimated_delivery
                      ? new Date(`${repair.estimated_delivery}T12:00:00`).toLocaleDateString('es-CL', {
                          day: 'numeric',
                          month: 'long',
                          year: 'numeric',
                        })
                      : 'No programada'}
                  </span>
                </p>
              </div>
            </div>

            {/* Ficha técnica de estampado */}
            <div className="border-t border-white/[0.07] pt-4 space-y-4">
              <h3 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider flex items-center gap-1.5">
                <Palette size={13} className="text-[#e0b45a]" />
                <span>Ficha técnica de estampado</span>
              </h3>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 bg-[#0f1116] border border-white/[0.07] p-4 rounded-xl text-xs">
                <div>
                  <p className="text-[11px] text-[#7c8492]">Técnica</p>
                  <p className="font-semibold text-[#f3f4f6] mt-0.5 uppercase font-mono">
                    {repair.print_technique ? repair.print_technique.replace(/_/g, ' ') : 'Sin especificar'}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] text-[#7c8492]">Ubicación</p>
                  <p className="font-semibold text-[#f3f4f6] mt-0.5">
                    {repair.print_location || 'Sin especificar'}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] text-[#7c8492]">Medidas</p>
                  <p className="font-semibold text-[#f3f4f6] mt-0.5">
                    {repair.print_dimensions || 'Sin especificar'}
                  </p>
                </div>
              </div>

              {/* Galería de diseño y mockup */}
              {(repair.design_file_url || repair.mockup_file_url) && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {[
                    {
                      url: repair.design_file_url,
                      title: 'Diseño / Arte original',
                      filename: `${repair.order_number}_arte_original`,
                    },
                    {
                      url: repair.mockup_file_url,
                      title: 'Previsualización Mockup',
                      filename: `${repair.order_number}_mockup_3d`,
                    },
                  ]
                    .filter((asset) => Boolean(asset.url))
                    .map((asset) => {
                      const src = asset.url.startsWith('http')
                        ? asset.url
                        : `${api.defaults.baseURL}${asset.url}`
                      return (
                        <div key={asset.title} className="space-y-2">
                          <div className="flex items-center justify-between gap-2">
                            <p className="text-xs font-medium text-[#c7cdd8]">{asset.title}</p>
                            <button
                              type="button"
                              onClick={() => onDownloadFile(asset.url, asset.filename)}
                              className="inline-flex items-center gap-1 text-[11px] font-medium text-[#f2cf82] bg-[#e0b45a]/10 hover:bg-[#e0b45a]/18 px-2.5 py-1 rounded-md border border-[#e0b45a]/25 transition-colors cursor-pointer"
                            >
                              <Download size={11} />
                              <span>Descargar</span>
                            </button>
                          </div>

                          <div
                            onClick={() => onOpenLightbox(asset.url)}
                            className="border border-white/[0.08] hover:border-[#e0b45a]/40 rounded-xl overflow-hidden bg-[#0c0e12] cursor-pointer relative group transition-colors h-60 flex items-center justify-center p-3"
                          >
                            <img
                              src={src}
                              alt={asset.title}
                              className="max-w-full max-h-full object-contain mx-auto transition-transform duration-200 group-hover:scale-[1.02]"
                            />
                            <div className="absolute inset-0 bg-black/55 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-2">
                              <span className="h-8 px-3 bg-[#14171d]/90 border border-white/[0.15] text-[#f3f4f6] rounded-lg text-xs font-medium inline-flex items-center gap-1.5">
                                <Eye size={13} />
                                Ampliar
                              </span>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation()
                                  onDownloadFile(asset.url, asset.filename)
                                }}
                                className="h-8 px-3 bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                              >
                                <Download size={13} />
                                Bajar
                              </button>
                            </div>
                          </div>
                        </div>
                      )
                    })}
                </div>
              )}

              {/* Identidad de marca (Brand Kits) */}
              {brandKits.length > 0 && (
                <div className="bg-[#0f1116] border border-white/[0.08] p-4 rounded-xl space-y-3">
                  <div className="flex items-center gap-2 border-b border-white/[0.06] pb-2">
                    <Palette size={13} className="text-[#e0b45a]" />
                    <h4 className="text-xs font-semibold text-[#f3f4f6]">
                      Identidad de marca del cliente
                    </h4>
                  </div>

                  {brandKits.map((kit) => (
                    <div key={kit.id} className="space-y-2">
                      <p className="text-xs font-medium text-[#d6dbe3]">{kit.brand_name}</p>
                      {kit.guidelines && (
                        <p className="text-xs text-[#949ba8] italic leading-relaxed">
                          &ldquo;{kit.guidelines}&rdquo;
                        </p>
                      )}
                      <div className="flex flex-wrap gap-2 pt-1">
                        {kit.colors.map((c, cIdx) => (
                          <button
                            key={cIdx}
                            type="button"
                            onClick={() => onCopyColor(c.hex)}
                            className="flex items-center gap-1.5 px-2 py-1 bg-[#14171d] border border-white/[0.09] hover:border-[#e0b45a]/45 rounded-lg cursor-pointer text-[11px] relative transition-colors"
                            title={`Copiar ${c.hex}`}
                          >
                            <span
                              className="w-3.5 h-3.5 rounded-full border border-white/15 shrink-0"
                              style={{ backgroundColor: c.hex }}
                            />
                            <span className="font-mono text-[#c7cdd8]">{c.hex}</span>
                            {copiedColor === c.hex && (
                              <span className="absolute -top-6 left-1/2 -translate-x-1/2 px-2 py-0.5 bg-[#e0b45a] text-[#0b0c0f] text-[10px] rounded font-semibold whitespace-nowrap">
                                Copiado
                              </span>
                            )}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Insumos y Materiales Consumidos */}
      <section className="bg-[#14171d] border border-white/[0.08] rounded-xl p-5 sm:p-6 space-y-4">
        <h2 className="text-xs font-semibold text-[#f3f4f6] uppercase tracking-wider border-b border-white/[0.07] pb-3 flex items-center gap-2">
          <Wrench size={14} className="text-[#e0b45a]" />
          <span>Insumos y Materiales Consumidos</span>
        </h2>

        {consumedMaterials.length === 0 ? (
          <p className="text-xs text-[#7c8492] bg-[#0f1116] border border-dashed border-white/[0.08] rounded-lg p-4 text-center">
            Aún no se han registrado insumos descontados para esta orden.
          </p>
        ) : (
          <div className="space-y-2">
            {consumedMaterials.map((rec) => (
              <div
                key={rec.id}
                className="flex justify-between items-center px-3.5 py-2.5 bg-[#0f1116] border border-white/[0.07] rounded-lg text-xs"
              >
                <span className="font-medium text-[#f3f4f6]">
                  {rec.name || rec.inventory_item?.name}
                </span>
                <span className="font-mono tabular-nums font-semibold bg-[#14171d] border border-white/[0.08] text-[#e0b45a] px-2.5 py-0.5 rounded-md">
                  x{rec.quantity}
                </span>
              </div>
            ))}
          </div>
        )}

        {repair.status === 'cancelado' && (
          <p className="text-xs text-[#949ba8]">
            Reabre la orden si necesitas registrar nuevos consumos de stock.
          </p>
        )}

        <div className="bg-[#0f1116] border border-white/[0.07] p-4 rounded-xl flex flex-col sm:flex-row gap-3 items-end">
          <div className="flex-1 w-full">
            <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">
              Insumo a descontar del stock
            </label>
            <select
              value={selectedSupply}
              disabled={addingSupply}
              onChange={(e) => setSelectedSupply(e.target.value)}
              className="w-full h-9 bg-[#0c0e12] border border-white/[0.1] rounded-lg px-3 text-xs text-[#f3f4f6]"
            >
              <option value="">Seleccionar insumo...</option>
              {inventoryItems.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} (Stock: {item.stock})
                </option>
              ))}
            </select>
          </div>

          <div className="w-full sm:w-24">
            <label className="text-[11px] font-medium text-[#949ba8] mb-1.5 block">Cantidad</label>
            <input
              type="number"
              min="1"
              step="1"
              value={supplyQuantity}
              disabled={addingSupply}
              onChange={(e) => setSupplyQuantity(e.target.value)}
              className="w-full h-9 bg-[#0c0e12] border border-white/[0.1] rounded-lg px-3 text-xs text-[#f3f4f6] font-mono tabular-nums"
            />
          </div>

          <button
            type="button"
            onClick={onAddSupply}
            disabled={addingSupply || !selectedSupply || repair.status === 'cancelado'}
            className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer transition-colors shrink-0 w-full sm:w-auto"
          >
            {addingSupply ? 'Agregando...' : 'Descontar'}
          </button>
        </div>
      </section>
    </div>
  )
}
