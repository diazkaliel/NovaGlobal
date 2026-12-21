import { useState, useEffect, useRef, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { CheckCircle2, AlertTriangle, X } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import {
  getBravoOrder as getRepair,
  updateBravoOrder as updateRepair,
  deleteBravoOrder as cancelOrder,
  updateBravoOrderStatus as updateRepairStatus,
  getBravoInventoryItems as getInventoryItems,
  addBravoOrderMaterials,
} from '../../api/bravo'
import {
  splitOrder,
  getBrandKits,
  createQAInspection,
  getQAInspection,
} from '../../api/bravoBlueprint'
import BravoBackground from '../../components/bravo/BravoBackground'
import BravoOrderHeader from '../../components/bravo/order-detail/BravoOrderHeader'
import BravoOrderSummaryCards from '../../components/bravo/order-detail/BravoOrderSummaryCards'
import BravoOrderProjectSpec from '../../components/bravo/order-detail/BravoOrderProjectSpec'
import BravoOrderSidebar from '../../components/bravo/order-detail/BravoOrderSidebar'
import BravoOrderModals from '../../components/bravo/order-detail/BravoOrderModals'
import { getChecklistTemplate } from '../../components/bravo/order-detail/printRepairSticker'
import api from '../../api/client'
import { getWhatsAppLink } from '../../utils/whatsapp'

export default function BravoOrderDetailPage() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const { id } = useParams()
  const navigate = useNavigate()

  const [repair, setRepair] = useState(null)
  const [client, setClient] = useState(null)
  const [brandKits, setBrandKits] = useState([])
  const [copiedColor, setCopiedColor] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  // Modales QA, Split, Pago y Lightbox
  const [showSplitModal, setShowSplitModal] = useState(false)
  const [showQAModal, setShowQAModal] = useState(false)
  const [qaChecklist, setQaChecklist] = useState({
    hilos_cortados: false,
    sin_manchas: false,
    curado_temperatura: false,
    empaque_correcto: false,
  })
  const [qaComments, setQaComments] = useState('')
  const [qaApprovedRecord, setQaApprovedRecord] = useState(null)
  const [qaWasteRecords, setQaWasteRecords] = useState([])
  const [showPaymentModal, setShowPaymentModal] = useState(false)
  const [paymentAmount, setPaymentAmount] = useState('')
  const [paymentMethod, setPaymentMethod] = useState('efectivo')
  const [splitRatio, setSplitRatio] = useState(0.5)
  const [lightboxImage, setLightboxImage] = useState(null)

  // Cotización rápida y acciones
  const [inputCost, setInputCost] = useState('')
  const [sendingQuote, setSendingQuote] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [uploadingDesign, setUploadingDesign] = useState(false)
  const [downloadingFile, setDownloadingFile] = useState(false)

  // Edición
  const [isEditing, setIsEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [formData, setFormData] = useState({
    device_type: '',
    brand: '',
    model: '',
    reported_issue: '',
    estimated_delivery: '',
    accessories: '',
    design_reference: '',
    repair_cost: '',
    deposit: '',
    deposit_payment_method: 'efectivo',
    final_payment_method: 'efectivo',
    client_name: '',
    client_phone: '',
    client_email: '',
    client_city: '',
    print_technique: '',
    print_location: '',
    print_dimensions: '',
    design_file_url: '',
    mockup_file_url: '',
  })

  // Consumo de insumos
  const [inventoryItems, setInventoryItems] = useState([])
  const [selectedSupply, setSelectedSupply] = useState('')
  const [supplyQuantity, setSupplyQuantity] = useState(1)
  const [addingSupply, setAddingSupply] = useState(false)
  const supplyInProgress = useRef(false)

  const handleCopyColor = (hex) => {
    navigator.clipboard.writeText(hex)
    setCopiedColor(hex)
    setTimeout(() => setCopiedColor(null), 1500)
  }

  const fetchRepair = useCallback(async () => {
    try {
      setLoading(true)
      setError('')
      let res
      if (id && isNaN(Number(id))) {
        res = await api.get(`/repairs/order/${id}`)
      } else {
        try {
          res = await getRepair(id)
        } catch {
          res = await api.get(`/repairs/order/${id}`)
        }
      }

      const data = res.data
      setRepair(data)
      setClient(data.client)
      setInputCost(
        data.repair_cost !== null && Number(data.repair_cost) !== 0
          ? String(Math.round(Number(data.repair_cost)))
          : ''
      )

      setFormData({
        device_type: data.device_type || '',
        brand: data.brand || '',
        model: data.model || '',
        reported_issue: data.reported_issue || '',
        estimated_delivery: data.estimated_delivery || '',
        accessories: data.accessories || '',
        design_reference: data.design_reference || '',
        repair_cost: data.repair_cost !== null ? data.repair_cost : '',
        deposit: data.deposit !== null ? data.deposit : '',
        deposit_payment_method: data.deposit_payment_method || 'efectivo',
        final_payment_method: data.final_payment_method || 'efectivo',
        client_name: data.client?.name || '',
        client_phone: data.client?.phone || '',
        client_email: data.client?.email || '',
        client_city: data.client?.city || '',
        print_technique: data.print_technique || '',
        print_location: data.print_location || '',
        print_dimensions: data.print_dimensions || '',
        design_file_url: data.design_file_url || '',
        mockup_file_url: data.mockup_file_url || '',
      })

      const supplies = []
      const pageSize = 200
      for (let skip = 0; ; skip += pageSize) {
        const { data: batch } = await getInventoryItems({
          category: 'insumo',
          skip,
          limit: pageSize,
        }).catch(() => ({ data: [] }))
        supplies.push(...(batch || []))
        if (!batch || batch.length < pageSize) break
      }
      setInventoryItems(supplies)

      if (data.client_id) {
        getBrandKits(data.client_id)
          .then((bk) => setBrandKits(bk.data || []))
          .catch(() => {})
      }

      const orderNumericId = data.id || id
      const buildBlankChecklist = () => {
        const template = getChecklistTemplate(data.device_type, data.print_technique)
        const initial = {}
        Object.keys(template).forEach((key) => {
          initial[key] = false
        })
        return initial
      }

      try {
        const qaRes = await getQAInspection(orderNumericId)
        setQaApprovedRecord(qaRes.data)
        if (qaRes.data) {
          setQaChecklist(qaRes.data.checklist_results || buildBlankChecklist())
          setQaComments(qaRes.data.comments || '')
          setQaWasteRecords(qaRes.data.waste_records || [])
        } else {
          setQaChecklist(buildBlankChecklist())
        }
      } catch {
        setQaChecklist(buildBlankChecklist())
        setQaApprovedRecord(null)
      }
    } catch (err) {
      console.error(err)
      setError('Error al obtener la información de la orden.')
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => {
    const timer = setTimeout(() => {
      fetchRepair()
    }, 0)
    return () => clearTimeout(timer)
  }, [fetchRepair])

  const handleSendQuote = async () => {
    const parsedCost = parseFloat(inputCost)
    if (!parsedCost || parsedCost <= 0) {
      setError('Ingresa un precio válido en CLP para enviar la cotización.')
      return
    }
    try {
      setSendingQuote(true)
      setError('')
      await updateRepair(repair.id, { repair_cost: parsedCost })
      await updateRepairStatus(repair.id, { new_status: 'presupuesto_enviado' })
      setSuccess('Cotización guardada y estado actualizado.')

      if (repair.client?.phone) {
        const waLink = getWhatsAppLink(repair.client.phone, 'cotizacion_bravo', {
          name: repair.client.name,
          order: repair.order_number,
          device_type: repair.device_type,
          model: repair.model,
          cost: parsedCost,
        })
        if (waLink) window.open(waLink, '_blank')
      }

      await fetchRepair()
    } catch (err) {
      console.error(err)
      setError('Error al guardar la cotización y enviar a WhatsApp.')
    } finally {
      setSendingQuote(false)
    }
  }

  const handleApproveManual = async () => {
    if (!window.confirm('¿Confirmar que el cliente aceptó el presupuesto y aprobar la orden?')) return
    try {
      await updateRepairStatus(repair.id, { new_status: 'diagnostico' })
      setRepair((prev) => (prev ? { ...prev, status: 'diagnostico' } : prev))
      setSuccess('Pedido aprobado y pasado a fase de diseño.')
      fetchRepair()
    } catch {
      setError('Error al aprobar la orden.')
    }
  }

  const handleRejectRequest = async () => {
    if (!window.confirm('¿Rechazar y cancelar esta solicitud?')) return
    try {
      await updateRepairStatus(repair.id, { new_status: 'cancelado' })
      setRepair((prev) => (prev ? { ...prev, status: 'cancelado' } : prev))
      setSuccess('Solicitud de pedido cancelada.')
      fetchRepair()
    } catch {
      setError('Error al rechazar la solicitud.')
    }
  }

  const handleCancelOrder = async () => {
    if (cancelling) return
    if (
      window.confirm(
        '¿Cancelar esta orden? Su ficha conservará los productos, consumos e historial registrados.'
      )
    ) {
      try {
        setCancelling(true)
        await cancelOrder(id)
        await fetchRepair()
      } catch {
        setError('Error al cancelar la orden. Revisa su estado e inténtalo otra vez.')
      } finally {
        setCancelling(false)
      }
    }
  }

  const handleStatusChange = async (newStatus) => {
    if (newStatus === 'listo' && (!qaApprovedRecord || !qaApprovedRecord.passed)) {
      setError(
        'Debes completar y aprobar el Control de Calidad (QA) antes de marcar el pedido como Listo.'
      )
      setShowQAModal(true)
      return
    }

    if (newStatus === 'entregado') {
      const cost = parseFloat(repair?.repair_cost || 0)
      const dep = parseFloat(repair?.deposit || 0)
      setPaymentAmount(String(Math.max(0, Math.round(cost - dep))))
      setPaymentMethod('efectivo')
      setShowPaymentModal(true)
      return
    }

    setError('')
    const previousStatus = repair?.status
    setRepair((prev) => (prev ? { ...prev, status: newStatus } : prev))

    try {
      await updateRepairStatus(id, { new_status: newStatus })
      setSuccess('Estado actualizado con éxito.')
      setTimeout(() => setSuccess(''), 3000)
      fetchRepair()
    } catch (err) {
      if (previousStatus) setRepair((prev) => (prev ? { ...prev, status: previousStatus } : prev))
      setError(err.response?.data?.detail || 'Error al actualizar el estado de la orden.')
    }
  }

  const handleDeliverConfirm = async () => {
    setError('')
    const previousStatus = repair?.status
    setRepair((prev) => (prev ? { ...prev, status: 'entregado' } : prev))
    setShowPaymentModal(false)

    try {
      await updateRepairStatus(id, {
        new_status: 'entregado',
        payment_amount: parseFloat(paymentAmount || 0),
        payment_method: paymentMethod,
      })
      setSuccess('Orden entregada y pago registrado.')
      setTimeout(() => setSuccess(''), 3000)
      fetchRepair()
    } catch (err) {
      if (previousStatus) setRepair((prev) => (prev ? { ...prev, status: previousStatus } : prev))
      setError(err.response?.data?.detail || 'Error al entregar la orden.')
    }
  }

  const handleSubmitQA = async (e) => {
    e.preventDefault()
    setError('')
    setSuccess('')
    try {
      const passed = Object.values(qaChecklist).every((val) => val === true)
      const res = await createQAInspection({
        order_id: parseInt(repair?.id || id, 10),
        checklist_results: qaChecklist,
        passed,
        comments: qaComments,
        waste_records: qaWasteRecords.length > 0 ? qaWasteRecords : null,
      })
      setQaApprovedRecord(res.data)
      setSuccess(
        passed
          ? 'Checklist de QA aprobado. Ya puedes marcar el pedido como Listo.'
          : 'Checklist de QA guardado (pendiente de aprobación completa).'
      )
      setShowQAModal(false)
      fetchRepair()
    } catch (err) {
      console.error(err)
      setError('Error al registrar el control de calidad.')
    }
  }

  const handleSplitOrder = async () => {
    setError('')
    setSuccess('')
    try {
      const res = await splitOrder(id, splitRatio)
      setSuccess(`Pedido dividido con éxito. Se generó el lote ${res.data.order_number}.`)
      setShowSplitModal(false)
      fetchRepair()
    } catch (err) {
      console.error(err)
      setError('Error al dividir el pedido.')
    }
  }

  const handleDesignUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setUploadingDesign(true)
    setError('')
    try {
      const formDataUpload = new FormData()
      formDataUpload.append('file', file)
      const res = await api.post('/inventory/upload', formDataUpload, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      setFormData((prev) => ({ ...prev, design_file_url: res.data.url || res.data.file_url }))
    } catch (err) {
      console.error(err)
      setError('Error al subir el archivo de diseño.')
    } finally {
      setUploadingDesign(false)
    }
  }

  const handleDownloadFile = async (url, defaultFilename) => {
    if (!url) return
    const fullUrl = url.startsWith('http') ? url : `${api.defaults.baseURL}${url}`
    setDownloadingFile(true)
    try {
      const res = await fetch(fullUrl)
      if (!res.ok) throw new Error('Respuesta de red inválida')
      const blob = await res.blob()
      const blobUrl = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = blobUrl
      const extension = url.split('.').pop()?.split('?')[0] || 'png'
      const cleanName = defaultFilename.endsWith(`.${extension}`)
        ? defaultFilename
        : `${defaultFilename}.${extension}`
      link.download = cleanName
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(blobUrl)
      setSuccess(`Descargando ${cleanName}...`)
      setTimeout(() => setSuccess(''), 2500)
    } catch (err) {
      console.error('Error al forzar descarga:', err)
      window.open(fullUrl, '_blank')
    } finally {
      setDownloadingFile(false)
    }
  }

  const handleDownloadAllAssets = async () => {
    if (repair?.design_file_url) {
      await handleDownloadFile(repair.design_file_url, `${repair.order_number}_arte_original`)
    }
    if (repair?.mockup_file_url) {
      setTimeout(() => {
        handleDownloadFile(repair.mockup_file_url, `${repair.order_number}_mockup_3d`)
      }, 600)
    }
  }

  const handleSave = async (e) => {
    e?.preventDefault()
    setError('')
    setSaving(true)

    if (repair.items?.length && formData.repair_cost === '') {
      setError('Ingresa el precio final acordado del pedido.')
      setSaving(false)
      return
    }

    const cost = formData.repair_cost === '' ? 0 : parseFloat(formData.repair_cost)
    const dep = formData.deposit === '' ? 0 : parseFloat(formData.deposit)

    if (cost < 0 || dep < 0) {
      setError('Los montos no pueden ser negativos.')
      setSaving(false)
      return
    }

    if (dep > cost) {
      setError('El abono no puede superar el valor total del trabajo.')
      setSaving(false)
      return
    }

    try {
      await updateRepair(id, {
        device_type: formData.device_type,
        brand: formData.brand,
        model: formData.model,
        reported_issue: formData.reported_issue,
        ...(cost !== Number(repair.repair_cost || 0) ? { repair_cost: cost } : {}),
        deposit: dep,
        deposit_payment_method: formData.deposit_payment_method || null,
        final_payment_method: formData.final_payment_method || null,
        estimated_delivery: formData.estimated_delivery || null,
        accessories: formData.accessories || null,
        design_reference: formData.design_reference || null,
        design_file_url: formData.design_file_url || null,
        mockup_file_url: formData.mockup_file_url || null,
        print_technique: formData.print_technique || null,
        print_location: formData.print_location || null,
        print_dimensions: formData.print_dimensions || null,
        client: {
          name: formData.client_name.trim(),
          phone: formData.client_phone.trim(),
          email: formData.client_email.trim() || null,
          city: formData.client_city.trim() || null,
        },
      })

      setSuccess('Orden y cliente actualizados con éxito.')
      setTimeout(() => setSuccess(''), 3500)
      setIsEditing(false)
      fetchRepair()
    } catch (err) {
      setError(err.response?.data?.detail || 'Error al guardar los cambios.')
    } finally {
      setSaving(false)
    }
  }

  const handleAddSupply = async () => {
    if (!selectedSupply || supplyInProgress.current) return
    const quantity = Number(supplyQuantity)
    if (!Number.isInteger(quantity) || quantity < 1) {
      setError('Ingresa una cantidad entera mayor que cero.')
      return
    }
    supplyInProgress.current = true
    setAddingSupply(true)
    setError('')
    try {
      await addBravoOrderMaterials(id, [{ item_id: Number(selectedSupply), quantity }])
      setSuccess('Material descontado y asignado a la orden.')
      setTimeout(() => setSuccess(''), 3000)
      setSelectedSupply('')
      setSupplyQuantity(1)
      await fetchRepair()
    } catch (err) {
      let msg = 'Error al descontar el material.'
      if (err.response?.data?.detail) {
        if (Array.isArray(err.response.data.detail)) {
          msg = err.response.data.detail.map((item) => `${item.loc.join('.')}: ${item.msg}`).join(', ')
        } else {
          msg = err.response.data.detail
        }
      }
      setError(msg)
    } finally {
      supplyInProgress.current = false
      setAddingSupply(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="w-7 h-7 border-2 border-[#e0b45a]/25 border-t-[#e0b45a] rounded-full animate-spin" />
      </div>
    )
  }

  if (!repair) {
    return (
      <div className="max-w-lg mx-auto text-center py-16 px-6 bg-[#14171d] border border-white/[0.08] rounded-xl space-y-3">
        <p className="text-sm text-[#c7cdd8]">No se pudo encontrar la orden especificada.</p>
        <button
          type="button"
          onClick={() => navigate('/bravo/orders')}
          className="h-9 px-4 rounded-lg bg-[#e0b45a] hover:bg-[#ecc676] text-[#0b0c0f] text-xs font-semibold cursor-pointer"
        >
          Volver a órdenes
        </button>
      </div>
    )
  }

  const hasCatalogItems = (repair.items?.length || 0) > 0
  const history = repair.history || []

  return (
    <div className="max-w-[1440px] mx-auto space-y-5 pb-16 text-left">
      <BravoBackground />

      {/* Alertas operativas */}
      <AnimatePresence>
        {error && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="flex items-center justify-between gap-3 bg-rose-500/10 border border-rose-500/30 text-rose-200 px-4 py-3 rounded-xl text-xs"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle size={14} className="text-rose-400 shrink-0" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={() => setError('')}
              className="p-1 hover:bg-white/10 rounded text-rose-300 cursor-pointer"
              aria-label="Cerrar error"
            >
              <X size={14} />
            </button>
          </motion.div>
        )}
        {success && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="flex items-center gap-2 bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 px-4 py-3 rounded-xl text-xs font-medium"
          >
            <CheckCircle2 size={14} className="text-emerald-400 shrink-0" />
            <span>{success}</span>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Cabecera y acciones principales */}
      <BravoOrderHeader
        repair={repair}
        client={client}
        hasCatalogItems={hasCatalogItems}
        isAdmin={isAdmin}
        isEditing={isEditing}
        saving={saving}
        cancelling={cancelling}
        downloadingFile={downloadingFile}
        inputCost={inputCost}
        setInputCost={setInputCost}
        sendingQuote={sendingQuote}
        onBack={() => navigate('/bravo/orders')}
        onSendQuote={handleSendQuote}
        onApproveManual={handleApproveManual}
        onRejectRequest={handleRejectRequest}
        onDownloadAllAssets={handleDownloadAllAssets}
        onStartEdit={() => setIsEditing(true)}
        onCancelEdit={() => {
          setIsEditing(false)
          setError('')
        }}
        onSave={handleSave}
        onCancelOrder={handleCancelOrder}
      />

      {/* Resumen de 3 columnas: Cliente, Estado y Finanzas */}
      <BravoOrderSummaryCards
        repair={repair}
        client={client}
        isAdmin={isAdmin}
        isEditing={isEditing}
        formData={formData}
        setFormData={setFormData}
        onStatusChange={handleStatusChange}
      />

      {/* Detalle de proyecto + barra lateral QA/Split/Historial */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <BravoOrderProjectSpec
          repair={repair}
          hasCatalogItems={hasCatalogItems}
          isEditing={isEditing}
          formData={formData}
          setFormData={setFormData}
          uploadingDesign={uploadingDesign}
          onDesignUpload={handleDesignUpload}
          onDownloadFile={handleDownloadFile}
          onOpenLightbox={setLightboxImage}
          brandKits={brandKits}
          copiedColor={copiedColor}
          onCopyColor={handleCopyColor}
          inventoryItems={inventoryItems}
          selectedSupply={selectedSupply}
          setSelectedSupply={setSelectedSupply}
          supplyQuantity={supplyQuantity}
          setSupplyQuantity={setSupplyQuantity}
          addingSupply={addingSupply}
          onAddSupply={handleAddSupply}
        />

        <BravoOrderSidebar
          repair={repair}
          qaApprovedRecord={qaApprovedRecord}
          history={history}
          onOpenQA={() => setShowQAModal(true)}
          onOpenSplit={() => setShowSplitModal(true)}
          onOpenChat={() => navigate(`/bravo/chats?client=${repair.client_id}`)}
        />
      </div>

      {/* Modales y Lightbox */}
      <BravoOrderModals
        repair={repair}
        inventoryItems={inventoryItems}
        showQAModal={showQAModal}
        setShowQAModal={setShowQAModal}
        qaChecklist={qaChecklist}
        setQaChecklist={setQaChecklist}
        qaComments={qaComments}
        setQaComments={setQaComments}
        qaWasteRecords={qaWasteRecords}
        setQaWasteRecords={setQaWasteRecords}
        onSubmitQA={handleSubmitQA}
        showSplitModal={showSplitModal}
        setShowSplitModal={setShowSplitModal}
        splitRatio={splitRatio}
        setSplitRatio={setSplitRatio}
        onSplitOrder={handleSplitOrder}
        showPaymentModal={showPaymentModal}
        setShowPaymentModal={setShowPaymentModal}
        paymentAmount={paymentAmount}
        setPaymentAmount={setPaymentAmount}
        paymentMethod={paymentMethod}
        setPaymentMethod={setPaymentMethod}
        onDeliverConfirm={handleDeliverConfirm}
        lightboxImage={lightboxImage}
        setLightboxImage={setLightboxImage}
        onDownloadFile={handleDownloadFile}
      />
    </div>
  )
}
