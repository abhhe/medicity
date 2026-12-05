import React, { useCallback, useEffect, useState } from 'react';
import { CalendarClock, Search, Trash2 } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  StatCard,
  SuccessBanner,
  riskVariant,
} from '../components/UI';

interface AtRiskBatch {
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  quantity: number;
  expiry_date: string;
  days_remaining: number;
  expiry_category: string;
  expected_consumed_before_expiry: number;
  quantity_at_risk: number;
  storage_requirements: string;
}

export const ExpiryPage: React.FC = () => {
  const [overview, setOverview] = useState<{
    counts: Record<string, number>;
    units: Record<string, number>;
    total_batches: number;
    at_risk_batches: AtRiskBatch[];
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AtRiskBatch | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get('/api/expiry/overview');
      setOverview(res.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleDeleteBatch = async () => {
    if (!deleteTarget) return;
    try {
      await api.delete(`/api/batches/${deleteTarget.batch_id}`);
      setSuccess(`Removed batch ${deleteTarget.batch_number} from inventory.`);
      setDeleteTarget(null);
      loadData();
    } catch (err) {
      setError(getErrorMessage(err));
      setDeleteTarget(null);
    }
  };

  if (loading && !overview) return <LoadingSpinner label="Analyzing FEFO batch expiry..." />;

  const items = (overview?.at_risk_batches || []).filter((b) => {
    const matchesSearch =
      b.medicine_name.toLowerCase().includes(search.toLowerCase()) ||
      b.facility_name.toLowerCase().includes(search.toLowerCase()) ||
      b.batch_number.toLowerCase().includes(search.toLowerCase());
    const matchesCat = !categoryFilter || b.expiry_category === categoryFilter;
    return matchesSearch && matchesCat;
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Batch &amp; Expiry Intelligence (FEFO)</h1>
        <p className="text-sm text-slate-500">
          First-Expiry-First-Out consumption projection, wastage risk detection, and cold-chain tracking
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {overview && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            title="Expired Batches"
            value={overview.counts.Expired || 0}
            subtitle={`${overview.units.Expired || 0} units blocked from transfer`}
            icon={<CalendarClock className="w-5 h-5" />}
            accent="red"
          />
          <StatCard
            title="Critical Expiry (<=15d)"
            value={overview.counts.Critical || 0}
            subtitle={`${overview.units.Critical || 0} units urgent`}
            icon={<CalendarClock className="w-5 h-5" />}
            accent="red"
          />
          <StatCard
            title="Approaching (16-45d)"
            value={overview.counts['Approaching Expiry'] || 0}
            subtitle={`${overview.units['Approaching Expiry'] || 0} units`}
            icon={<CalendarClock className="w-5 h-5" />}
            accent="amber"
          />
          <StatCard
            title="Safe Batches (>45d)"
            value={overview.counts.Safe || 0}
            subtitle={`${overview.units.Safe || 0} units`}
            icon={<CalendarClock className="w-5 h-5" />}
            accent="green"
          />
        </div>
      )}

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search batch number, medicine, or facility..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg"
          />
        </div>
        <select
          aria-label="Filter by expiry category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
        >
          <option value="">All At-Risk Categories</option>
          <option value="Expired">Expired</option>
          <option value="Critical">Critical (&le;15d)</option>
          <option value="Approaching Expiry">Approaching Expiry (16-45d)</option>
        </select>
      </Card>

      {items.length === 0 ? (
        <EmptyState
          title="No at-risk batches match your filter"
          description="All matching batches are within safe expiry thresholds."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
                <tr>
                  <th className="py-3 px-4">Batch &amp; Storage</th>
                  <th className="py-3 px-4">Facility &amp; Medicine</th>
                  <th className="py-3 px-4">Qty</th>
                  <th className="py-3 px-4">Expiry &amp; Days Left</th>
                  <th className="py-3 px-4">FEFO Consumed / At Risk</th>
                  <th className="py-3 px-4">Category</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {items.map((b) => (
                  <tr key={b.batch_id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <code className="text-xs font-semibold text-navy-800 bg-slate-100 px-1.5 py-0.5 rounded">
                        {b.batch_number}
                      </code>
                      <p className="text-[11px] text-slate-500 mt-1">{b.storage_requirements}</p>
                    </td>
                    <td className="py-3 px-4">
                      <p className="font-semibold text-slate-900">{b.medicine_name}</p>
                      <p className="text-xs text-slate-500">{b.facility_name}</p>
                    </td>
                    <td className="py-3 px-4 font-semibold">{b.quantity}</td>
                    <td className="py-3 px-4 text-xs">
                      <p className="font-medium">{b.expiry_date}</p>
                      <p className={b.days_remaining <= 0 ? 'text-red-600 font-semibold' : 'text-slate-500'}>
                        {b.days_remaining <= 0 ? `Expired ${Math.abs(b.days_remaining)}d ago` : `${b.days_remaining} days left`}
                      </p>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <span className="text-emerald-700">{b.expected_consumed_before_expiry} consumed</span>
                      {' / '}
                      <span className="text-red-700 font-semibold">{b.quantity_at_risk} at risk</span>
                    </td>
                    <td className="py-3 px-4">
                      <Badge variant={riskVariant(b.expiry_category)}>{b.expiry_category}</Badge>
                    </td>
                    <td className="py-3 px-4 text-right">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setDeleteTarget(b)}
                        title="Dispose / remove batch"
                      >
                        <Trash2 className="w-3.5 h-3.5 text-red-600" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        title="Dispose Batch Record"
        message={`Are you sure you want to remove batch ${deleteTarget?.batch_number} (${deleteTarget?.quantity} units) from active inventory?`}
        confirmLabel="Remove Batch"
        danger
        onConfirm={handleDeleteBatch}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
