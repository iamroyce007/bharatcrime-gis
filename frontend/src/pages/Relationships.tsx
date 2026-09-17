import { useState } from "react";
import { CartesianGrid, ComposedChart, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/PageHeader";
import { CategorySelect, YearSelect } from "@/components/filters/Filters";
import { Badge, Callout, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Segmented, Select, Stat } from "@/components/ui/primitives";
import { axisProps, tooltipStyle, useChartTheme } from "@/charts/theme";
import { useActiveDataset, useAnalysis, useSummary, useYears } from "@/hooks/queries";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import type { Relationship } from "@/types/api";
import { fmtNum, fmtP, humanize } from "@/utils/format";

export default function Relationships() {
  const { dataset } = useActiveDataset();
  const { year } = useYears();
  const f = useFilters();
  const ds = dataset?.dataset_id;
  const popOk = useSummary(ds).data?.data.population_available ?? false;
  const vars = useAnalysis(["rel-vars", ds], () => api.relationshipVariables(ds!), !!ds);
  const [variable, setVariable] = useState<string>("population_density");
  const [response, setResponse] = useState<"rate" | "count" | "density">("rate");
  const effResponse = popOk ? response : "count";
  const q = useAnalysis(["relationship", ds, year, f.category, variable, effResponse], () => api.relationship({ dataset: ds, year, category: f.category, variable, response: effResponse }), !!ds && !!year && !!variable);
  const d = q.data?.data;
  const varList = vars.data?.data ?? [];
  const isDemo = dataset?.kind === "demo";

  return (
    <div>
      <PageHeader
        eyebrow="Analyse"
        title="Spatial Relationship Analysis"
        description="How do recorded crime rates co-vary with geographic context across districts? Correlation, robust regression and a spatial-autocorrelation check on residuals."
      />
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
        <div className="w-24"><YearSelect /></div>
        <div className="w-56"><CategorySelect /></div>
        <Segmented label="Crime variable (y)" value={effResponse} onChange={setResponse} size="sm" options={[{ value: "rate", label: "Rate /100k", disabled: !popOk }, { value: "count", label: "Count" }, { value: "density", label: "Density" }]} />
        <div className="w-72">
          <Select label="Context variable (x)" value={variable} onChange={(e) => setVariable(e.target.value)}>
            {varList.map((v) => <option key={v.id} value={v.id}>{humanize(v.id)}{v.source.includes("synthetic") ? " — synthetic (demo)" : ""}</option>)}
          </Select>
        </div>
      </div>

      <div className="p-6">
        <Callout tone="accent" title="Association ≠ causation" className="mb-4">
          These statistics describe how two district-level variables vary together. They cannot show that a geographic feature causes crime, and district-level associations must not be applied to individuals or neighbourhoods (ecological fallacy).
          {isDemo && " In demo mode both variables are synthetic."}
        </Callout>
        {q.isLoading ? <LoadingBlock className="h-96" /> : q.error ? <ErrorState error={q.error} className="h-96" /> : d?.status !== "ok" ? <EmptyState className="h-96" title="Not enough data">{d?.message}</EmptyState> : (
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
            <Card>
              <CardHeader title={`${humanize(effResponse === "rate" ? "crime rate per 100k" : effResponse)} vs ${humanize(variable)}`} eyebrow={`${d.n} districts · ${year} · log axes`} />
              <RelScatter d={d} />
            </Card>
            <div className="flex flex-col gap-4">
              <Card>
                <CardHeader title="Correlation" eyebrow="log1p-transformed for Pearson" info="Pearson's r measures linear association (on log scales, reducing skew); Spearman's ρ measures monotonic association on ranks and is robust to outliers. 95% CI via Fisher z-transform." />
                <div className="grid grid-cols-2 gap-3 px-4 py-3">
                  <Stat label="Pearson r" value={fmtNum(d.pearson.r, 3)} sub={`95% CI [${fmtNum(d.pearson.ci95[0], 2)}, ${fmtNum(d.pearson.ci95[1], 2)}] · p ${fmtP(d.pearson.p_value)}`} />
                  <Stat label="Spearman ρ" value={fmtNum(d.spearman.rho, 3)} sub={`p ${fmtP(d.spearman.p_value)}`} />
                </div>
              </Card>
              <Card>
                <CardHeader title="OLS regression (HC3 robust SE)" eyebrow={d.ols.formula} />
                <div className="grid grid-cols-2 gap-3 px-4 py-3">
                  <Stat label="Coefficient β" value={fmtNum(d.ols.coef, 3)} sub={`95% CI [${fmtNum(d.ols.ci95[0], 2)}, ${fmtNum(d.ols.ci95[1], 2)}]`} />
                  <Stat label="p-value" value={fmtP(d.ols.p_value)} />
                  <Stat label="R²" value={fmtNum(d.ols.r_squared, 3)} />
                  <Stat label="AIC" value={fmtNum(d.ols.aic, 0)} />
                </div>
                {d.ols.interpretation && <div className="border-t border-line px-4 py-2 text-[12px] leading-relaxed text-ink-2">{d.ols.interpretation}.</div>}
              </Card>
              {d.residual_morans_i && (
                <Card>
                  <CardHeader title="Residual spatial autocorrelation" eyebrow="Moran's I on OLS residuals" info="If residuals of neighbouring districts resemble each other, observations are not independent: standard errors are too small and a spatial lag/error model is needed." />
                  <div className="grid grid-cols-3 gap-3 px-4 py-3">
                    <Stat label="Moran's I" value={fmtNum(d.residual_morans_i.I, 3)} />
                    <Stat label="z" value={fmtNum(d.residual_morans_i.z, 2)} />
                    <Stat label="p (perm.)" value={fmtP(d.residual_morans_i.p_permutation)} />
                  </div>
                  <div className="border-t border-line px-4 py-2 text-[12px] text-ink-2">
                    <Badge tone={(d.residual_morans_i.p_permutation ?? 1) < 0.05 ? "warn" : "ok"}>{(d.residual_morans_i.p_permutation ?? 1) < 0.05 ? "assumption violated" : "ok"}</Badge>{" "}
                    {d.residual_morans_i.interpretation}
                  </div>
                </Card>
              )}
            </div>
            <Callout className="xl:col-span-2">{d.causation_note}</Callout>
          </div>
        )}
      </div>
    </div>
  );
}

function RelScatter({ d }: { d: Relationship }) {
  const t = useChartTheme();
  const data = d.scatter.filter((s) => s.x > 0 && s.y > 0);
  const line = d.fit_line.filter((p) => p.x > 0 && p.y > 0);
  return (
    <div className="p-3">
      <ResponsiveContainer width="100%" height={460}>
        <ComposedChart margin={{ top: 8, right: 16, bottom: 16, left: 4 }}>
          <CartesianGrid stroke={t.grid} />
          <XAxis type="number" dataKey="x" scale="log" domain={["auto", "auto"]} allowDataOverflow {...axisProps(t)} tickFormatter={(v) => fmtNum(v, v < 10 ? 1 : 0)} label={{ value: humanize(d.variable), position: "insideBottom", offset: -8, fill: t.axis, fontSize: 11 }} />
          <YAxis type="number" dataKey="y" scale="log" domain={["auto", "auto"]} allowDataOverflow {...axisProps(t)} width={56} tickFormatter={(v) => fmtNum(v, 0)} />
          <Tooltip {...tooltipStyle(t)} content={({ payload }) => { const p = payload?.[0]?.payload as { name?: string; x: number; y: number } | undefined; return p?.name ? <div className="glass px-2 py-1 text-xs"><b>{p.name}</b><div className="num">x {fmtNum(p.x, 2)} · y {fmtNum(p.y, 1)}</div></div> : null; }} />
          <Scatter data={data} fill={t.teal} fillOpacity={0.55} shape="circle" isAnimationActive={false} />
          <Line data={line} dataKey="y" stroke={t.accent} strokeWidth={2.2} dot={false} isAnimationActive={false} type="monotone" />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
