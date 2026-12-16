import {
  BrowserRouter,
  Routes,
  Route,
  NavLink,
  Navigate,
} from "react-router-dom";
import DatasetsPage from "./pages/DatasetsPage";
import DatasetDetailPage from "./pages/DatasetDetailPage";
import DashboardPage from "./pages/DashboardPage";
import AuditDetailPage from "./pages/AuditDetailPage";

export default function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen flex flex-col">
        <header className="border-b bg-white">
          <nav className="max-w-6xl mx-auto px-6 h-14 flex items-center gap-6">
            <h1 className="font-semibold">Enterprise Data Audit</h1>
            <NavLink
              to="/datasets"
              className={({ isActive }) =>
                `text-sm ${isActive ? "text-blue-600 font-medium" : "text-slate-600 hover:text-slate-900"}`
              }
            >
              Datasets
            </NavLink>
            <NavLink
              to="/dashboard"
              className={({ isActive }) =>
                `text-sm ${isActive ? "text-blue-600 font-medium" : "text-slate-600 hover:text-slate-900"}`
              }
            >
              Dashboard
            </NavLink>
          </nav>
        </header>
        <main className="flex-1 max-w-6xl mx-auto w-full px-6 py-8">
          <Routes>
            <Route path="/" element={<Navigate to="/datasets" replace />} />
            <Route path="/datasets" element={<DatasetsPage />} />
            <Route path="/datasets/:id" element={<DatasetDetailPage />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/audits/:id" element={<AuditDetailPage />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}
