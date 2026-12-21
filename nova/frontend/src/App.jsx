import { Suspense, lazy } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import { isLocalHost } from './utils/system'

// Layouts y páginas cargados bajo demanda (code-splitting por ruta)
const NovaLayout = lazy(() => import('./components/NovaLayout'))
const BravoLayout = lazy(() => import('./components/bravo/BravoLayout'))

const LoginPage = lazy(() => import('./pages/LoginPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const RepairsPage = lazy(() => import('./pages/RepairsPage'))
const NewRepairPage = lazy(() => import('./pages/NewRepairPage'))
const RepairDetailPage = lazy(() => import('./pages/RepairDetailPage'))
const BatteriesPage = lazy(() => import('./pages/BatteriesPage'))
const InventoryPage = lazy(() => import('./pages/InventoryPage'))
const ScreenPricesPage = lazy(() => import('./pages/ScreenPricesPage'))
const ClientsPage = lazy(() => import('./pages/ClientsPage'))
const ClientDetailPage = lazy(() => import('./pages/ClientDetailPage'))
const StatsPage = lazy(() => import('./pages/StatsPage'))
const FullCalendarPage = lazy(() => import('./pages/FullCalendarPage'))
const DiagnosticAssistantPage = lazy(() => import('./pages/DiagnosticAssistantPage'))
const SalesPage = lazy(() => import('./pages/SalesPage'))
const CashRegisterPage = lazy(() => import('./pages/CashRegisterPage'))
const AdminUsersAndAttendancePage = lazy(() => import('./pages/AdminUsersAndAttendancePage'))

// Bravo Pages
const BravoLoginPage = lazy(() => import('./pages/bravo/BravoLoginPage'))
const BravoDashboardPage = lazy(() => import('./pages/bravo/BravoDashboardPage'))
const BravoProductsPage = lazy(() => import('./pages/bravo/BravoProductsPage'))
const BravoNewProductPage = lazy(() => import('./pages/bravo/BravoNewProductPage'))
const BravoNewOrderPage = lazy(() => import('./pages/bravo/BravoNewOrderPage'))
const BravoOrdersPage = lazy(() => import('./pages/bravo/BravoOrdersPage'))
const BravoPendingApprovalsPage = lazy(() => import('./pages/bravo/BravoPendingApprovalsPage'))
const BravoOrderDetailPage = lazy(() => import('./pages/bravo/BravoOrderDetailPage'))
const BravoClientsPage = lazy(() => import('./pages/bravo/BravoClientsPage'))
const BravoClientDetailPage = lazy(() => import('./pages/bravo/BravoClientDetailPage'))
const BravoStatsPage = lazy(() => import('./pages/bravo/BravoStatsPage'))
const BravoAdminWebPage = lazy(() => import('./pages/bravo/BravoAdminWebPage'))
const BravoSalesPage = lazy(() => import('./pages/bravo/BravoSalesPage'))
const BravoCashRegisterPage = lazy(() => import('./pages/bravo/BravoCashRegisterPage'))
const MachinesPage = lazy(() => import('./pages/bravo/MachinesPage'))
const BravoChatsPage = lazy(() => import('./pages/bravo/BravoChatsPage'))
const BravoQuotationsPage = lazy(() => import('./pages/bravo/BravoQuotationsPage'))
const CustomerEstimate = lazy(() =>
  import('./components/NovaWorkshop').then((m) => ({ default: m.CustomerEstimate }))
)
const BravoPublicQuotationPage = lazy(() => import('./pages/bravo/BravoPublicQuotationPage'))
const BravoPriceMenuPage = lazy(() => import('./pages/bravo/BravoPriceMenuPage'))
const BravoShowroomPage = lazy(() => import('./pages/bravo/BravoShowroomPage'))
const BravoProductionBoardPage = lazy(() => import('./pages/bravo/BravoProductionBoardPage'))

// Public Subdomain Pages
const NovaPublicPage = lazy(() => import('./pages/public/NovaPublicPage'))
const BravoPublicPage = lazy(() => import('./pages/public/BravoPublicPage'))
const LandingPortalPage = lazy(() => import('./pages/LandingPortalPage'))
const AdminWebPage = lazy(() => import('./pages/AdminWebPage'))
const BravoProofingPage = lazy(() => import('./pages/public/BravoProofingPage'))
const BravoCatalogFullPage = lazy(() => import('./pages/public/BravoCatalogFullPage'))

function RouteFallback() {
  return (
    <div className="min-h-screen bg-[#0b0c0f] flex items-center justify-center">
      <div className="flex items-center gap-3 text-xs font-mono uppercase tracking-widest text-[#949ba8]">
        <span className="w-2 h-2 rounded-full bg-[#e0b45a] animate-pulse" />
        <span>Cargando vista...</span>
      </div>
    </div>
  )
}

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

  if (loading) return <RouteFallback />
  if (!user) {
    const loginTarget = allowedSystem === 'bravo'
      ? '/bravo/login'
      : allowedSystem === 'nova'
        ? '/nova/login'
        : '/login'
    return <Navigate to={loginTarget} replace />
  }

  if (!isDev && !isAdminHost(host)) {
    return <Navigate to="/" replace />
  }

  const userSystem = user.system || (user.role === 'admin' ? 'all' : 'nova')
  if (user.role !== 'admin' && userSystem !== 'all') {
    if (allowedSystem && userSystem !== allowedSystem) {
      return <Navigate to={userSystem === 'bravo' ? '/bravo' : '/dashboard'} replace />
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

  if (!isDev && !isAdminHost(host)) {
    const parts = host.split('.')
    const rootDomain = parts.slice(-2).join('.')
    const system = host.includes('bravo') ? 'bravo' : 'nova'
    window.location.href = `https://admin-${system}.${rootDomain}/login`
    return null
  }

  if (user) {
    if (user.role !== 'admin' && user.system && user.system !== 'all') {
      return <Navigate to={user.system === 'bravo' ? '/bravo' : '/dashboard'} replace />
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

  if (loading) return <RouteFallback />

  const isAdminDomain = isAdminHost(host)
  if (isAdminDomain) {
    if (user) {
      return <DashboardDispatcher />
    }
    return <Navigate to="/login" replace />
  }

  const isBravo = devOverride ? devOverride === 'bravo' : (host.includes('bravo') || isDev)
  return isBravo ? <BravoPublicPage /> : <NovaPublicPage />
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            {/* Public Subdomain Routes */}
            <Route path="/" element={<RootDispatcher />} />
            <Route path="/simulador" element={<BravoPublicPage />} />
            <Route path="/bravo-public" element={<BravoPublicPage />} />
            <Route path="/nova-public" element={<NovaPublicPage />} />
            <Route path="/public" element={<BravoPublicPage />} />

            {/* Public Proofing & Catalog Portals */}
            <Route path="/bravo/proof/:orderNumber" element={<BravoProofingPage />} />
            <Route path="/bravo/catalogo" element={<BravoCatalogFullPage />} />
            <Route path="/nova/presupuesto/:token" element={<CustomerEstimate />} />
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
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  )
}
