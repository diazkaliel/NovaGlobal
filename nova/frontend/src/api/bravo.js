import api from './client'
import { retryablePost } from './retryablePost'

// Bravo tiene contratos propios: los ID de Nova no son válidos en estos endpoints.
export const getBravoOrders = (params = {}) => api.get('/bravo/orders', { params })
export const getBravoOrderCounts = () => api.get('/bravo/orders/counts')
export const getBravoCalendarOrders = (params) => api.get('/bravo/calendar', { params })
export const createBravoQuote = (items) => api.post('/bravo/quote', { items })
export const getBravoCatalog = (params = {}, signal) =>
  api.get('/bravo/catalog', { params, signal })
export const getBravoOrder = (orderId) => api.get(`/bravo/orders/${orderId}`)
export const createBravoOrder = (order) => retryablePost(api, '/bravo/orders', order)
export const updateBravoOrder = (orderId, changes) => api.patch(`/bravo/orders/${orderId}`, changes)
export const updateBravoOrderStatus = (orderId, statusOrPayload, note = null) => {
  // Soportamos tanto firma posicional (orderId, 'listo', 'nota') como payload objeto ({ new_status, payment_amount, ... })
  const body = typeof statusOrPayload === 'object' && statusOrPayload !== null
    ? statusOrPayload
    : { new_status: statusOrPayload, note }
  return api.patch(`/bravo/orders/${orderId}/status`, body)
}
export const deleteBravoOrder = (orderId) => api.delete(`/bravo/orders/${orderId}`)
export const approveBravoOrder = (orderId, payload) =>
  api.post(`/bravo/orders/${orderId}/approve`, payload)
export const rejectBravoOrder = (orderId, payload) =>
  api.post(`/bravo/orders/${orderId}/reject`, payload)

export const getBravoInventoryItems = (params = {}) => api.get('/bravo/inventory', { params })
export const createBravoInventoryItem = (product) => api.post('/bravo/inventory', product)
export const updateBravoInventoryItem = (productId, changes) => api.patch(`/bravo/inventory/${productId}`, changes)
export const deleteBravoInventoryItem = (productId) => api.delete(`/bravo/inventory/${productId}`)
export const addBravoOrderMaterials = (orderId, materials) =>
  retryablePost(api, `/bravo/orders/${orderId}/materials`, materials)
