import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { LoginPage } from '../pages/LoginPage';
import { Badge, StatCard } from '../components/UI';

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

  it('renders StatCard and Badge components accurately', () => {
    render(
      <div>
        <StatCard title="Critical Risks" value={4} icon={<span>!</span>} accent="red" />
        <Badge variant="critical">Critical</Badge>
      </div>
    );
    expect(screen.getByText('Critical Risks')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
    expect(screen.getByText('Critical')).toBeInTheDocument();
  });
});
