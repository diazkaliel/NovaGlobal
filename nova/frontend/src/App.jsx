import { useState } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import { isLocalHost } from './utils/system'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import RepairsPage from './pages/RepairsPage'
import NewRepairPage from './pages/NewRepairPage'
import RepairDetailPage from './pages/RepairDetailPage'
import BatteriesPage from './pages/BatteriesPage'
import InventoryPage from './pages/InventoryPage'
import ScreenPricesPage from './pages/ScreenPricesPage'
import ClientsPage from './pages/ClientsPage'
import ClientDetailPage from './pages/ClientDetailPage'
import StatsPage from './pages/StatsPage'
import FullCalendarPage from './pages/FullCalendarPage'
import DiagnosticAssistantPage from './pages/DiagnosticAssistantPage'
import SalesPage from './pages/SalesPage'
import CashRegisterPage from './pages/CashRegisterPage'
import AdminUsersAndAttendancePage from './pages/AdminUsersAndAttendancePage'
import NovaLayout from './components/NovaLayout'

// Bravo Pages
import SystemSelectorPage from './pages/SystemSelectorPage'
import BravoLoginPage from './pages/bravo/BravoLoginPage'
import BravoDashboardPage from './pages/bravo/BravoDashboardPage'
import BravoProductsPage from './pages/bravo/BravoProductsPage'
import BravoNewProductPage from './pages/bravo/BravoNewProductPage'
import BravoNewOrderPage from './pages/bravo/BravoNewOrderPage'
import BravoOrdersPage from './pages/bravo/BravoOrdersPage'
import BravoPendingApprovalsPage from './pages/bravo/BravoPendingApprovalsPage'
import BravoOrderDetailPage from './pages/bravo/BravoOrderDetailPage'
import BravoClientsPage from './pages/bravo/BravoClientsPage'
import BravoClientDetailPage from './pages/bravo/BravoClientDetailPage'
import BravoStatsPage from './pages/bravo/BravoStatsPage'
import BravoAdminWebPage from './pages/bravo/BravoAdminWebPage'
import BravoSalesPage from './pages/bravo/BravoSalesPage'
import BravoCashRegisterPage from './pages/bravo/BravoCashRegisterPage'
import MachinesPage from './pages/bravo/MachinesPage'
import BravoChatsPage from './pages/bravo/BravoChatsPage'
import BravoQuotationsPage from './pages/bravo/BravoQuotationsPage'
import { CustomerEstimate } from './components/NovaWorkshop'
import BravoPublicQuotationPage from './pages/bravo/BravoPublicQuotationPage'
import BravoPriceMenuPage from './pages/bravo/BravoPriceMenuPage'
import BravoShowroomPage from './pages/bravo/BravoShowroomPage'
import BravoProductionBoardPage from './pages/bravo/BravoProductionBoardPage'

import BravoLayout from './components/bravo/BravoLayout'

// Public Subdomain Pages
import NovaPublicPage from './pages/public/NovaPublicPage'
import BravoPublicPage from './pages/public/BravoPublicPage'
import LandingPortalPage from './pages/LandingPortalPage'
import AdminWebPage from './pages/AdminWebPage'
import BravoProofingPage from './pages/public/BravoProofingPage'
import BravoCatalogFullPage from './pages/public/BravoCatalogFullPage'

const isAdminHost = (host) => {
  if (!host) return false
  const h = host.toLowerCase()
  return h.startsWith('admin.') || h.startsWith('admin-') || h === 'admin' || h.includes('admin')
}

const getActiveSystem = () => {
  const host = window.location.hostname.toLowerCase()
  const devOverride = localStorage.getItem('dev_override')
  if (devOverride) return devOverride
  return host.includes('bravo') ? 'bravo' : 'nova'
}

function PrivateRoute({ children, allowedSystem }) {
  const { user, loading } = useAuth()
  const host = window.location.hostname.toLowerCase()
  const isDev = isLocalHost(host)

  if (allowedSystem && isDev) {
    localStorage.setItem('selected_system', allowedSystem)
    localStorage.setItem('dev_override', allowedSystem)
  }

  if (loading) return (
    <div className="min-h-screen bg-[#09090a] flex items-center justify-center">
      <div className="text-[#d4af67] text-sm font-mono uppercase tracking-widest animate-pulse">Cargando laboratorio...</div>
    </div>
  )
  if (!user) {
    const loginTarget = allowedSystem === 'bravo'
      ? '/bravo/login'
      : allowedSystem === 'nova'
        ? '/nova/login'
        : '/login'
    return <Navigate to={loginTarget} replace />
  }

  // En producción, si el dominio no es de administración (no empieza con admin- o admin.), no permitimos ver paneles privados
  if (!isDev && !isAdminHost(host)) {
    return <Navigate to="/" replace />
  }

  // 1. REGLA ESTRICTA DE AISLAMIENTO POR TIENDA:
  // Si el usuario es un trabajador normal (no admin), solo puede acceder a su sistema asignado.
  const userSystem = user.system || (user.role === 'admin' ? 'all' : 'nova')
  if (user.role !== 'admin' && userSystem !== 'all') {
    if (allowedSystem && userSystem !== allowedSystem) {
      // Intento de cruzar de tienda -> Redirigir de inmediato a su tienda autorizada
      return <Navigate to={userSystem === 'bravo' ? "/bravo" : "/dashboard"} replace />
    }
  }

  return children
}

function PublicRoute({ children, forcedSystem = null }) {
  const { user, loading } = useAuth()
  if (loading) return null

  const host = window.location.hostname.toLowerCase()
  const isDev = isLocalHost(host)

  if (forcedSystem && isDev) {
    localStorage.setItem('dev_override', forcedSystem)
    localStorage.setItem('selected_system', forcedSystem)
  }

  // En producción, si un usuario accede a /login desde un dominio público, lo redirigimos al subdominio admin correspondiente
  if (!isDev && !isAdminHost(host)) {
    const parts = host.split('.')
    const rootDomain = parts.slice(-2).join('.')
    const system = host.includes('bravo') ? 'bravo' : 'nova'
    window.location.href = `https://admin-${system}.${rootDomain}/login`
    return null
  }

  if (user) {
    if (user.role !== 'admin' && user.system && user.system !== 'all') {
      return <Navigate to={user.system === 'bravo' ? "/bravo" : "/dashboard"} replace />
    }
    if (forcedSystem === 'nova') {
      return <Navigate to="/dashboard" replace />
    }
    if (forcedSystem === 'bravo') {
      return <Navigate to="/bravo" replace />
    }
    const devOverride = isDev ? localStorage.getItem('dev_override') : null
    if (devOverride === 'bravo' || host.includes('bravo')) {
      return <Navigate to="/bravo" replace />
    }
    return <Navigate to="/dashboard" replace />
  }
  return children
}

function DashboardDispatcher() {
  const { user } = useAuth()
  const host = window.location.hostname.toLowerCase()
  const isDev = isLocalHost(host)

  if (user && user.role !== 'admin' && user.system && user.system !== 'all') {
    return user.system === 'bravo' ? <Navigate to="/bravo" replace /> : <Navigate to="/dashboard" replace />
  }
  const devOverride = isDev ? localStorage.getItem('dev_override') : null
  if (devOverride === 'bravo' || host.includes('bravo')) {
    return <Navigate to="/bravo" replace />
  }
  return <Navigate to="/dashboard" replace />
}

function LoginDispatcher({ forcedSystem = null }) {
  const activeSystem = forcedSystem || getActiveSystem()
  const isBravo = activeSystem === 'bravo'

  return isBravo ? <BravoLoginPage /> : <LoginPage />
}

function RootDispatcher() {
  const { user, loading } = useAuth()
  const host = window.location.hostname.toLowerCase()
  const isDev = isLocalHost(host)
  const devOverride = isDev ? localStorage.getItem('dev_override') : null

  if (loading) return (
    <div className="min-h-screen bg-gray-950 flex items-center justify-center">
      <div className="text-cyan-400 text-xl animate-pulse">Cargando...</div>
    </div>
  )

  const isAdminDomain = isAdminHost(host)

  // En dominios administrativos (admin.* o admin-*):
  if (isAdminDomain) {
    if (user) {
      return <DashboardDispatcher />
    }
    return <Navigate to="/login" replace />
  }

  const isBravo = devOverride ? devOverride === 'bravo' : (host.includes('bravo') || isDev)

  return isBravo ? (
    <BravoPublicPage />
  ) : (
    <NovaPublicPage />
  )
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          {/* Public Subdomain Routes */}
          <Route path="/" element={<RootDispatcher />} />
          <Route path="/simulador" element={<BravoPublicPage />} />
          <Route path="/bravo-public" element={<BravoPublicPage />} />
          <Route path="/nova-public" element={<NovaPublicPage />} />
          <Route path="/public" element={<BravoPublicPage />} />
          
          {/* Public Proofing Portal */}
          <Route path="/bravo/proof/:orderNumber" element={<BravoProofingPage />} />
          <Route path="/bravo/catalogo" element={<BravoCatalogFullPage />} />

          <Route path="/nova/presupuesto/:token" element={<CustomerEstimate />} />
          {/* Public Quotation Portal */}
          <Route path="/bravo/cotizacion/:quoteNumber" element={<BravoPublicQuotationPage />} />
          
          {/* Public Portal Selector Route */}
          <Route path="/portal" element={<LandingPortalPage />} />

          {/* Public Authentication Routes */}
          <Route path="/login" element={<PublicRoute><LoginDispatcher /></PublicRoute>} />
          <Route path="/bravo/login" element={<PublicRoute forcedSystem="bravo"><LoginDispatcher forcedSystem="bravo" /></PublicRoute>} />
          <Route path="/nova/login" element={<PublicRoute forcedSystem="nova"><LoginDispatcher forcedSystem="nova" /></PublicRoute>} />

          {/* Selector & Dispatched Root */}
          <Route path="/select-system" element={<PrivateRoute><DashboardDispatcher /></PrivateRoute>} />

          {/* Nova System Routes */}
          <Route element={<PrivateRoute allowedSystem="nova"><NovaLayout /></PrivateRoute>}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/repairs" element={<RepairsPage />} />
            <Route path="/repairs/new" element={<NewRepairPage />} />
            <Route path="/repairs/:id" element={<RepairDetailPage />} />
            <Route path="/batteries" element={<BatteriesPage />} />
            <Route path="/inventory" element={<InventoryPage />} />
            <Route path="/screen-prices" element={<ScreenPricesPage />} />
            <Route path="/clients" element={<ClientsPage />} />
            <Route path="/clients/:id" element={<ClientDetailPage />} />
            <Route path="/stats" element={<StatsPage />} />
            <Route path="/calendar" element={<FullCalendarPage />} />
            <Route path="/diagnostics" element={<DiagnosticAssistantPage />} />
            <Route path="/sales" element={<SalesPage />} />
            <Route path="/cash-register" element={<CashRegisterPage />} />
            <Route path="/admin-web" element={<AdminWebPage />} />
            <Route path="/users-attendance" element={<AdminUsersAndAttendancePage system="nova" />} />
          </Route>

          {/* Bravo System Routes */}
          <Route element={<PrivateRoute allowedSystem="bravo"><BravoLayout /></PrivateRoute>}>
            <Route path="/bravo" element={<BravoDashboardPage />} />
            <Route path="/bravo/approvals" element={<BravoPendingApprovalsPage />} />
            <Route path="/bravo/orders" element={<BravoOrdersPage />} />
          <Route path="/bravo/showroom" element={<BravoShowroomPage />} />
          <Route path="/bravo/production" element={<BravoProductionBoardPage />} />
            <Route path="/bravo/orders/new" element={<BravoNewOrderPage />} />
            <Route path="/bravo/orders/:id" element={<BravoOrderDetailPage />} />
            <Route path="/bravo/products" element={<BravoProductsPage />} />
            <Route path="/bravo/products/new" element={<BravoNewProductPage />} />
            <Route path="/bravo/price-menu" element={<BravoPriceMenuPage />} />
            <Route path="/bravo/clients" element={<BravoClientsPage />} />
            <Route path="/bravo/clients/:id" element={<BravoClientDetailPage />} />
            <Route path="/bravo/stats" element={<BravoStatsPage />} />
            <Route path="/bravo/sales" element={<BravoSalesPage />} />
            <Route path="/bravo/cash-register" element={<BravoCashRegisterPage />} />
            <Route path="/bravo/machines" element={<MachinesPage />} />
            <Route path="/bravo/admin-web" element={<BravoAdminWebPage />} />
            <Route path="/bravo/chats" element={<BravoChatsPage />} />
            <Route path="/bravo/quotations" element={<BravoQuotationsPage />} />
            <Route path="/bravo/users-attendance" element={<AdminUsersAndAttendancePage system="bravo" />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}