import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import AppLayout from "./layouts/AppLayout";
import { ROLES } from "./utils/permissions";

const LoginPage = lazy(() => import("./pages/LoginPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const IncidentsPage = lazy(() => import("./pages/IncidentsPage"));
const ResourcesPage = lazy(() => import("./pages/ResourcesPage"));
const IntelligencePage = lazy(() => import("./pages/IntelligencePage"));
const AssignmentsPage = lazy(() => import("./pages/AssignmentsPage"));
const IngestionPage = lazy(() => import("./pages/IngestionPage"));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage"));
const AuditLogsPage = lazy(() => import("./pages/AuditLogsPage"));
const UsersPage = lazy(() => import("./pages/UsersPage"));

const intelligenceRoles = [ROLES.ADMIN, ROLES.DISPATCHER, ROLES.ANALYST];
const adminRoles = [ROLES.ADMIN];

export default function App() {
  return (
    <Suspense fallback={<div className="app-loading">Loading page…</div>}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/incidents" element={<IncidentsPage />} />
            <Route path="/resources" element={<ResourcesPage />} />
            <Route path="/intelligence" element={<ProtectedRoute roles={intelligenceRoles} />}>
              <Route index element={<IntelligencePage />} />
            </Route>
            <Route path="/assignments" element={<AssignmentsPage />} />
            <Route path="/ingestion" element={<IngestionPage />} />
            <Route path="/evaluation" element={<EvaluationPage />} />
            <Route path="/audit-logs" element={<AuditLogsPage />} />
            <Route path="/users" element={<ProtectedRoute roles={adminRoles} />}>
              <Route index element={<UsersPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
