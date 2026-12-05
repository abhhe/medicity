import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { DashboardLayout } from './layouts/DashboardLayout';
import { LoadingSpinner } from './components/UI';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { PredictionsPage } from './pages/PredictionsPage';
import { RedistributionPage } from './pages/RedistributionPage';
import { TransfersPage } from './pages/TransfersPage';
import { ProcurementPage } from './pages/ProcurementPage';
import { ExpiryPage } from './pages/ExpiryPage';
import { SimulationPage } from './pages/SimulationPage';
import { AssistantPage } from './pages/AssistantPage';
import { FacilitiesPage } from './pages/FacilitiesPage';
import { MedicinesPage } from './pages/MedicinesPage';
import { InventoryPage } from './pages/InventoryPage';
import { ReportsPage } from './pages/ReportsPage';
import { AlertsPage } from './pages/AlertsPage';
import { UsersPage } from './pages/UsersPage';
import { SettingsPage } from './pages/SettingsPage';

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { token, loading } = useAuth();
  if (loading) return <LoadingSpinner label="Verifying session..." />;
  if (!token) return <Navigate to="/login" replace />;
  return <>{children}</>;
};

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<DashboardPage />} />
            <Route path="predictions" element={<PredictionsPage />} />
            <Route path="redistribution" element={<RedistributionPage />} />
            <Route path="transfers" element={<TransfersPage />} />
            <Route path="procurement" element={<ProcurementPage />} />
            <Route path="expiry" element={<ExpiryPage />} />
            <Route path="simulation" element={<SimulationPage />} />
            <Route path="assistant" element={<AssistantPage />} />
            <Route path="facilities" element={<FacilitiesPage />} />
            <Route path="medicines" element={<MedicinesPage />} />
            <Route path="inventory" element={<InventoryPage />} />
            <Route path="reports" element={<ReportsPage />} />
            <Route path="alerts" element={<AlertsPage />} />
            <Route path="users" element={<UsersPage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
