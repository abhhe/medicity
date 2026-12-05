import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { DashboardLayout } from '../layouts/DashboardLayout';
import { AssistantPage } from '../pages/AssistantPage';
import { LoginPage } from '../pages/LoginPage';
import { Badge, ConfirmDialog, ErrorBanner, StatCard } from '../components/UI';
import { api } from '../services/api';

describe('MediSaarthi AI Frontend', () => {
  it('renders login page with demo role quick-fill buttons', () => {
    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText('MediSaarthi AI')).toBeInTheDocument();
    expect(screen.getByText('Network Admin')).toBeInTheDocument();
    expect(screen.getByText('Facility A Manager')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Network Admin'));
    const emailInput = screen.getByLabelText(/email address/i) as HTMLInputElement;
    expect(emailInput.value).toBe('network@medisaarthi.ai');
  });

  it('displays API error banner when login fails', async () => {
    vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Invalid email or password'));
    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.click(screen.getByText('Network Admin'));
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByText(/invalid email or password/i)).toBeInTheDocument();
    });
  });

  it('renders StatCard, Badge, ErrorBanner, and ConfirmDialog accurately', () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <div>
        <StatCard title="Critical Risks" value={4} icon={<span>!</span>} accent="red" />
        <Badge variant="critical">Critical</Badge>
        <ErrorBanner message="Network timeout" />
        <ConfirmDialog
          open={true}
          title="Confirm Action"
          message="Proceed with transfer?"
          onConfirm={onConfirm}
          onCancel={onCancel}
        />
      </div>
    );
    expect(screen.getByText('Critical Risks')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
    expect(screen.getByText('Network timeout')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('renders DashboardLayout with Back button and sidebar navigation', () => {
    window.localStorage.setItem(
      'medisaarthi_user',
      JSON.stringify({
        id: 1,
        full_name: 'Priya Nair',
        email: 'network@medisaarthi.ai',
        role: 'Network Administrator',
        facility_id: null,
        is_active: true,
      })
    );
    window.localStorage.setItem('medisaarthi_token', 'test-token');

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/predictions']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByRole('button', { name: /go back/i })).toBeInTheDocument();
    expect(screen.getByText('Central Dashboard')).toBeInTheDocument();
    expect(screen.getByText('What-If Simulation')).toBeInTheDocument();
    window.localStorage.clear();
  });

  it('renders AssistantPage and displays grounded response on quick-prompt click', async () => {
    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        answer: 'Facility A is at Critical risk for Medicine X.',
        provider: 'Deterministic Supply-Chain Engine',
        supporting_data: {},
        disclaimer: 'Decision-support only.',
      },
    });

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>
    );

    const promptBtn = screen.getByText('Which medicines may run out in the next seven days?');
    fireEvent.click(promptBtn);

    await waitFor(() => {
      expect(screen.getByText(/Facility A is at Critical risk/i)).toBeInTheDocument();
    });
  });
});
