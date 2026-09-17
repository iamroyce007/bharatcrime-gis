import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BrainCircuit, Play, ShieldAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { PageHeader } from "@/components/PageHeader";
import { CategorySelect } from "@/components/filters/Filters";
import { Badge, Button, Callout, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Select } from "@/components/ui/primitives";
import { HBar, SignedBars } from "@/charts/Charts";
import { axisProps, tooltipStyle, useChartTheme } from "@/charts/theme";
import { useActiveDataset, useAnalysis } from "@/hooks/queries";
import { api } from "@/services/api";
import type { MLRun } from "@/types/api";
import { fmtInt, fmtNum, humanize } from "@/utils/format";

const MODELS = [
  { id: "naive", label: "Baseline: last year" },
  { id: "poisson", label: "Poisson GLM" },
  { id: "random_forest", label: "Random Forest" },
  { id: "xgboost", label: "XGBoost" },
];

export default function MLAnalysis() {
  const { dataset } = useActiveDataset();
  const ds = dataset?.dataset_id;
  const status = useAnalysis(["ml-status", ds], () => api.mlStatus(ds!), !!ds);
  const [category, setCategory] = useState<string | null>("theft");
  const [models, setModels] = useState<string[]>(["naive", "poisson", "random_forest", "xgboost"]);
  const [run, setRun] = useState<MLRun | null>(null);
  const qc = useQueryClient();
  const train = useMutation({
    mutationFn: () => api.mlTrain({ dataset: ds!, category, models, compute_shap: true }),
    onSuccess: (r) => { setRun(r.data); qc.invalidateQueries({ queryKey: ["ml-runs"] }); },
  });
  const st = status.data?.data;
  const xgbOk = st?.xgboost.available ?? false;

  return (
    <div>
      <PageHeader
        eyebrow="Analyse · optional"
        title="Machine Learning Analysis"
        description="Explainable models of aggregate recorded counts for district-year units, validated strictly out-of-time. A research tool for understanding patterns — not a forecasting service."
      />
      <div className="grid gap-4 p-6 xl:grid-cols-[360px_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title="Configure run" eyebrow="target: recorded count per district-year" />
            <div className="flex flex-col gap-3 px-4 py-3">
              <CategorySelect value={category} onChange={setCategory} />
              <div className="flex flex-col gap-1.5">
                <span className="eyebrow">Models</span>
                {MODELS.map((m) => {
                  const disabled = m.id === "xgboost" && !xgbOk;
                  return (
                    <label key={m.id} className={`flex items-center gap-2 text-[13px] ${disabled ? "opacity-50" : ""}`} title={disabled ? st?.xgboost.message ?? "" : undefined}>
                      <input type="checkbox" className="accent-[var(--accent)]" disabled={disabled || m.id === "naive"} checked={models.includes(m.id) && !disabled} onChange={(e) => setModels(e.target.checked ? [...models, m.id] : models.filter((x) => x !== m.id))} />
                      {m.label}
                      {m.id === "naive" && <Badge tone="neutral">always</Badge>}
                      {disabled && <Badge tone="warn">unavailable</Badge>}
                    </label>
                  );
                })}
                {!xgbOk && st?.xgboost.message && <div className="text-[11px] leading-snug text-muted">{st.xgboost.message}</div>}
              </div>
              {status.isLoading ? <LoadingBlock className="min-h-10" /> : st && !st.available ? (
                <Callout tone="warn" title="ML unavailable">{st.message}</Callout>
              ) : (
                <Button variant="primary" loading={train.isPending} onClick={() => train.mutate()} disabled={!ds}>
                  {!train.isPending && <Play className="size-3.5" />} {train.isPending ? "Training & validating…" : "Train and validate"}
                </Button>
              )}
              {st && <div className="text-[11.5px] text-muted">{st.years_available.length} years available ({st.years_available[0]}–{st.years_available[st.years_available.length - 1]}). Minimum required: {st.min_years_required}.</div>}
            </div>
          </Card>
          <Callout title={<span className="flex items-center gap-1.5"><ShieldAlert className="size-3.5 text-accent" /> Scope & ethics</span>}>
            Units are districts × years. No individual-level data exist in this system, so no individual can be scored. Predictions of aggregate recorded counts largely reflect past recording and must not drive policing or resource decisions on their own. Feature importance and SHAP explain the <i>model</i>, not causes in the world.
          </Callout>
          <Callout title="Validation design">
            Random train/test splits leak future information in panel data. Here: <b>train</b> on older years → select on the <b>validation</b> year → report on the newest, held-out <b>test</b> year. Rolling-origin CV adds out-of-time error estimates inside the training period.
          </Callout>
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {train.error ? <Card><ErrorState error={train.error} /></Card> : null}
          {!run && !train.isPending && <Card><EmptyState className="h-96" icon={<BrainCircuit className="size-6" />} title="No run yet">Configure and train to see validation metrics, cross-validation, feature importance and SHAP explanations.</EmptyState></Card>}
          {train.isPending && <Card><LoadingBlock className="h-96" label="Fitting models with rolling-origin validation and SHAP (≈10–20 s)" /></Card>}
          {run && run.status === "unavailable" && <Card><EmptyState className="h-64" title="ML analysis unavailable">{run.message}</EmptyState></Card>}
          {run && run.status === "complete" && <RunResults run={run} />}
        </div>
      </div>
    </div>
  );
}

function SplitTimeline({ split }: { split: NonNullable<MLRun["split"]> }) {
  const years = [...split.train_years, split.validation_period, split.test_period];
  return (
    <div className="px-4 py-3">
      <div className="flex gap-1">
        {years.map((y) => {
          const kind = y === split.test_period ? "test" : y === split.validation_period ? "validation" : "train";
          return (
            <div key={y} className="flex-1">
              <div className={`h-6 rounded-sm ${kind === "train" ? "bg-teal/60" : kind === "validation" ? "bg-accent/70" : "bg-danger/70"}`} />
              <div className="num mt-1 text-center text-[10.5px] text-muted">{y}</div>
            </div>
          );
        })}
      </div>
      <div className="mt-2 flex flex-wrap gap-4 text-[12px] text-ink-2">
        <span><span className="mr-1 inline-block size-2.5 rounded-sm bg-teal/60" />Training period {split.training_period[0]}–{split.training_period[1]}</span>
        <span><span className="mr-1 inline-block size-2.5 rounded-sm bg-accent/70" />Validation period {split.validation_period}</span>
        <span><span className="mr-1 inline-block size-2.5 rounded-sm bg-danger/70" />Test period {split.test_period}</span>
      </div>
      <div className="mt-1 text-[11px] text-muted">Two earlier years are consumed by lag features (t−1, t−2).</div>
    </div>
  );
}

function RunResults({ run }: { run: MLRun }) {
  const t = useChartTheme();
  const ok = (run.models ?? []).filter((m) => m.status === "ok");
  const baseline = ok.find((m) => m.model === "naive");
  const importanceModel = run.feature_importance?.xgboost ? "xgboost" : "random_forest";
  const importance = run.feature_importance?.[importanceModel] ?? [];
  const units = run.shap?.per_unit ?? [];
  const [unit, setUnit] = useState<string | null>(null);
  const selected = units.find((u) => u.district_id === unit) ?? units[0];
  const cvRows = useMemo(() => {
    const years = Array.from(new Set(ok.flatMap((m) => m.cross_validation?.folds.map((f) => f.validation_year) ?? []))).sort();
    return years.map((y) => ({ year: y, ...Object.fromEntries(ok.map((m) => [m.model, m.cross_validation?.folds.find((f) => f.validation_year === y)?.mae ?? null])) }));
  }, [ok]);

  return (
    <>
      <Card>
        <CardHeader title="Temporal split" eyebrow={`${run.unit_counts?.districts} districts · ${fmtInt(run.unit_counts?.rows)} district-years · run ${run.run_id}`} actions={run.selected_model && <Badge tone="accent">selected: {run.selected_model.model} ({run.selected_model.criterion})</Badge>} />
        {run.split && <SplitTimeline split={run.split} />}
        {run.warnings?.map((w) => <div key={w} className="border-t border-line px-4 py-2 text-[12px] text-warn">{w}</div>)}
      </Card>

      <Card className="overflow-hidden">
        <CardHeader title="Model comparison" eyebrow="lower MAE / RMSE is better · skill vs baseline = 1 − MAE/MAE_baseline" info="MAE: mean absolute error in cases. RMSE penalises large errors. R² on counts is inflated by between-district size differences, so compare against the persistence baseline." />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-[12.5px]">
            <thead className="text-left text-muted">
              <tr className="border-b border-line">
                <th className="px-4 py-2 font-medium">Model</th>
                <th className="px-3 py-2 text-right font-medium">CV MAE</th>
                <th className="px-3 py-2 text-right font-medium">Val MAE</th>
                <th className="px-3 py-2 text-right font-medium">Test MAE</th>
                <th className="px-3 py-2 text-right font-medium">Test RMSE</th>
                <th className="px-3 py-2 text-right font-medium">Test R²</th>
                <th className="px-3 py-2 text-right font-medium">WAPE</th>
                <th className="px-4 py-2 text-right font-medium">Skill vs baseline</th>
              </tr>
            </thead>
            <tbody>
              {(run.models ?? []).map((m) => (
                <tr key={m.model} className="border-b border-line/60">
                  <td className="px-4 py-2"><div className="text-ink">{m.label}</div><div className="text-[11px] text-muted">{m.family}</div></td>
                  {m.status === "ok" ? (<>
                    <td className="num px-3 py-2 text-right">{fmtNum(m.cross_validation?.mean_mae, 1)}</td>
                    <td className="num px-3 py-2 text-right">{fmtNum(m.validation?.mae, 1)}</td>
                    <td className="num px-3 py-2 text-right font-semibold">{fmtNum(m.test?.mae, 1)}</td>
                    <td className="num px-3 py-2 text-right">{fmtNum(m.test?.rmse, 1)}</td>
                    <td className="num px-3 py-2 text-right">{fmtNum(m.test?.r2, 3)}</td>
                    <td className="num px-3 py-2 text-right">{fmtNum(m.test?.wape_pct, 1)}%</td>
                    <td className="num px-4 py-2 text-right">{baseline && m.model !== "naive" ? <SkillBadge v={1 - (m.test!.mae / baseline.test!.mae)} /> : "—"}</td>
                  </>) : <td colSpan={7} className="px-3 py-2 text-muted">{m.message}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="border-t border-line px-4 py-2 text-[11.5px] text-muted">If complex models do not beat the persistence baseline, that is a finding: year-to-year recorded counts are dominated by their own history.</div>
      </Card>

      <div className="grid gap-4 2xl:grid-cols-2">
        <Card>
          <CardHeader title="Rolling-origin cross-validation" eyebrow="MAE by validation year (expanding window)" />
          <div className="p-3">
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={cvRows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid stroke={t.grid} vertical={false} />
                <XAxis dataKey="year" {...axisProps(t)} />
                <YAxis {...axisProps(t)} width={48} />
                <Tooltip {...tooltipStyle(t)} formatter={(v, n) => [fmtNum(Number(v), 1), String(n)]} />
                {ok.map((m, i) => <Line key={m.model} dataKey={m.model} stroke={t.series[i]} strokeWidth={2} dot={{ r: 2.5 }} isAnimationActive={false} />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <CardHeader title="Feature importance" eyebrow={`${importanceModel} · impurity-based`} info="Impurity-based importance is biased toward high-cardinality continuous features; SHAP (right) is the more reliable explanation." />
          <div className="px-2 py-3">{importance.length ? <HBar data={importance.slice(0, 12).map((f) => ({ label: humanize(f.feature), value: f.importance * 100 }))} formatter={(v) => `${v.toFixed(1)}%`} color={t.teal} /> : <EmptyState title="No tree model in this run" />}</div>
        </Card>
        <Card>
          <CardHeader title="SHAP — global" eyebrow={run.shap?.status === "ok" ? `${run.shap.model} · mean |SHAP| over ${run.shap.n_explained} test district-years · ${run.shap.output_space}` : "unavailable"} info="SHAP values attribute each prediction to features (Shapley values from cooperative game theory). Mean |SHAP| ranks features by average contribution magnitude." />
          <div className="px-2 py-3">{run.shap?.status === "ok" ? <HBar data={(run.shap.global ?? []).slice(0, 12).map((g) => ({ label: humanize(g.feature), value: g.mean_abs_shap }))} formatter={(v) => fmtNum(v, 2)} /> : <EmptyState title="SHAP unavailable">{run.shap?.message}</EmptyState>}</div>
        </Card>
        <Card>
          <CardHeader title="SHAP — one district-year" eyebrow="contribution to this prediction (positive raises the estimate)" actions={units.length > 0 && (
            <div className="w-52"><Select aria-label="District to explain" value={selected?.district_id} onChange={(e) => setUnit(e.target.value)}>{units.map((u) => <option key={u.district_id} value={u.district_id}>{run.test_predictions?.find((p) => p.district_id === u.district_id)?.name ?? u.district_id}</option>)}</Select></div>
          )} />
          <div className="px-2 py-3">{selected ? <SignedBars data={selected.contributions.map((c) => ({ feature: `${humanize(c.feature)} = ${fmtNum(c.value, 1)}`, value: c.shap }))} /> : <EmptyState title="No explanations" />}</div>
        </Card>
      </div>

      {run.test_predictions && (
        <Card>
          <CardHeader title="Held-out test year: recorded vs estimated" eyebrow={`${run.split?.test_period} · ${run.test_predictions[0]?.model} · log–log`} />
          <div className="p-3">
            <ResponsiveContainer width="100%" height={340}>
              <ScatterChart margin={{ top: 8, right: 16, bottom: 12, left: 4 }}>
                <CartesianGrid stroke={t.grid} />
                <XAxis type="number" dataKey="count" name="Recorded" scale="log" domain={["auto", "auto"]} allowDataOverflow {...axisProps(t)} tickFormatter={(v) => fmtInt(v)} label={{ value: "recorded", position: "insideBottom", offset: -6, fill: t.axis, fontSize: 11 }} />
                <YAxis type="number" dataKey="predicted" name="Estimated" scale="log" domain={["auto", "auto"]} allowDataOverflow {...axisProps(t)} width={56} tickFormatter={(v) => fmtInt(v)} />
                <ZAxis range={[18, 18]} />
                <ReferenceLine segment={[{ x: 1, y: 1 }, { x: 1e6, y: 1e6 }]} stroke={t.axis} strokeDasharray="4 3" ifOverflow="hidden" />
                <Tooltip {...tooltipStyle(t)} content={({ payload }) => { const p = payload?.[0]?.payload as { name?: string; count: number; predicted: number } | undefined; return p ? <div className="glass px-2 py-1 text-xs"><b>{p.name}</b><div className="num">recorded {fmtInt(p.count)} · est. {fmtInt(p.predicted)}</div></div> : null; }} />
                <Scatter data={run.test_predictions.filter((p) => p.count > 0 && p.predicted > 0)} fill={t.accent} fillOpacity={0.55} isAnimationActive={false} />
              </ScatterChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}
      <Callout>{run.disclaimer}</Callout>
    </>
  );
}

function SkillBadge({ v }: { v: number }) {
  return <Badge tone={v > 0.02 ? "ok" : v < -0.02 ? "danger" : "neutral"}>{v > 0 ? "+" : ""}{(v * 100).toFixed(1)}%</Badge>;
}
