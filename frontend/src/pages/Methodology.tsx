import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { PageHeader } from "@/components/PageHeader";
import { Callout, Card } from "@/components/ui/primitives";

export const DISCLAIMER =
  "This system analyzes reported and recorded crime data at aggregate geographic and temporal levels. It does not determine whether an individual is likely to commit a crime, does not profile individuals or communities, and should not be used as the sole basis for policing or resource-allocation decisions. Reported crime data may reflect reporting, recording, and data-collection practices in addition to underlying crime incidence.";

const PIPELINE = ["Data ingestion", "Cleaning", "Geographic matching", "Normalisation", "Spatial analysis", "Temporal analysis", "ML", "Visualisation"];

const TOC = [
  ["pipeline", "Pipeline"], ["ingestion", "Ingestion & cleaning"], ["matching", "Geographic matching"], ["normalisation", "Population normalisation"],
  ["kde", "Kernel density"], ["moran", "Moran's I"], ["gistar", "Getis–Ord Gi*"], ["dbscan", "DBSCAN / HDBSCAN / K-Means"],
  ["relationships", "Relationships"], ["justice", "Arrest & conviction rates"], ["population", "Population & density"], ["ml", "XGBoost & validation"], ["shap", "SHAP"], ["ethics", "Ethics & limitations"],
];

export default function Methodology() {
  const { hash } = useLocation();
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: "smooth" });
  }, [hash]);

  return (
    <div>
      <PageHeader eyebrow="Reference" title="Methodology" description="How BharatCrime GIS turns published aggregate tables into spatial and temporal statistics — with the assumptions each step makes." />
      <div className="grid gap-8 px-6 py-6 xl:grid-cols-[200px_minmax(0,760px)]">
        <nav aria-label="Contents" className="hidden xl:block">
          <div className="sticky top-6 flex flex-col gap-1 text-[12.5px]">
            <div className="eyebrow mb-1">Contents</div>
            {TOC.map(([id, label]) => <a key={id} href={`#${id}`} className="text-muted hover:text-accent">{label}</a>)}
          </div>
        </nav>
        <article className="prose-method">
          <Callout tone="accent" title="Disclaimer">{DISCLAIMER}</Callout>

          <h2 id="pipeline">Pipeline</h2>
          <div className="my-4 flex flex-col items-stretch gap-0">
            {PIPELINE.map((s, i) => (
              <div key={s} className="flex flex-col items-center">
                <div className="w-64 rounded-md border border-line bg-panel px-4 py-2 text-center text-[13px] font-medium text-ink shadow-sm">
                  <span className="num mr-2 text-accent">{String(i + 1).padStart(2, "0")}</span>{s}
                </div>
                {i < PIPELINE.length - 1 && <div className="h-4 w-px bg-line-strong" />}
              </div>
            ))}
          </div>

          <h2 id="ingestion">Data ingestion & cleaning</h2>
          <p>The importer accepts NCRB "wide" tables (one column per crime head) and "long" tables (category + count). It detects and normalises column names, maps crime heads to a documented taxonomy, and validates every value. Nothing is imputed:</p>
          <ul>
            <li>Rows with invalid years, negative/fractional/non-numeric counts are excluded and counted in the import report.</li>
            <li>Published TOTAL rows and "Total IPC crimes" columns are never stored as categories, preventing double counting.</li>
            <li>Exact duplicates are reported; the first occurrence is kept and duplicates are never summed.</li>
            <li>Columns resembling individual-level personal data cause rejection — the platform only accepts aggregates.</li>
          </ul>

          <p><b>Crime heads in the district release.</b> NCRB nests roughly 120 IPC heads up to four levels deep and prints a sub-total at every level, so <code>Hurt (Total)</code> already contains <code>Simple Hurt (Total)</code>, which contains five more. Matching heads by name would double count, so each category names one published column number plus a header fragment that must still appear there — a re-ordered edition stops the import instead of quietly reading the wrong column. <code>Other IPC crimes</code> is then the published total minus everything mapped, which makes the categories exhaustive and mutually exclusive: &ldquo;All categories&rdquo; reproduces NCRB&rsquo;s own total exactly, and any overlap would show up as a negative residual and abort the import.</p>

          <h2 id="matching">Geographic matching</h2>
          <div className="formula">{"crime dataset → state normalisation → district normalisation → boundary matching → validation → PostGIS"}</div>
          <p>Names are normalised (diacritics removed, "&" → "and", punctuation stripped), then matched in order: exact → curated alias (e.g. Bangalore ↔ Bengaluru, Gurgaon ↔ Gurugram, Calcutta ↔ Kolkata) → police commissionerate approximated to its revenue district (flagged) → fuzzy match within the same state (flagged for review) → reorganised states (e.g. pre-2014 Andhra Pradesh records for districts now in Telangana). Anything else is reported as unmatched, never guessed.</p>
          <p>Railway police (GRP), CID and similar units have no district territory: they are kept in state totals and excluded from district maps. Boundaries carry <code>geography_version</code>, <code>effective_year</code> and <code>source</code>; historical districts do not always map one-to-one to current polygons.</p>
          <p><b>Police districts vs revenue districts.</b> NCRB reports by <i>police</i> district, which is not the unit the map draws. A revenue district is often split across several police units — Jaipur alone is reported as East, West, North, South, Rural, Crime and Metro — so those are folded into the parent district and their counts <b>summed</b>. The source also writes some names back to front (<code>Kameng East</code> → <code>East Kameng</code>), which is flipped to the registry spelling. Every qualifier is stripped only <i>after</i> the full name has failed, so real names like <code>East Godavari</code> and <code>North Goa</code> match themselves. A mapped district's figure can therefore cover a slightly different area than its polygon, and that is recorded in the import report.</p>
          <p><b>What is never guessed.</b> Districts created after the boundary vintage — Andhra Pradesh went from 13 to 26 in 2022, Rajasthan added 17 in 2023 — have no polygon here. They are listed by name in the import report and left unmatched rather than fuzzy-matched onto a neighbour, which is why a State/UT total can exceed the sum of its mapped districts. For the 2023 district release that is 725 of 735 districts and 96.6% of recorded cases.</p>

          <h2 id="normalisation">Population normalisation</h2>
          <div className="formula">{"rate_i,t = cases_i,t / population_i,t × 100,000"}</div>
          <p>Raw counts mostly track population size, so maps default to rates. A rate is computed only when a population value exists for that district-year; state rates require every mapped district to have one. Missing denominators are displayed as "no data" (hatched), never as zero. Population figures between censuses are projections with their own error.</p>
          <p>A dataset that carries its own population table is always used first. When it does not — NCRB's State/UT tables carry none — the denominator falls back to the official projection layer described under <a href="#population">Population &amp; density</a>, which is the same series NCRB itself uses. The two are never mixed silently: every response states which denominator produced it.</p>

          <h2 id="kde">Kernel Density Estimation (KDE)</h2>
          <div className="formula">{"f̂(s) = 1/(n·h²) · Σᵢ K( ‖s − sᵢ‖ / h ),   K(u) = (1/2π)·exp(−u²/2)"}</div>
          <p>KDE smooths point locations into a continuous surface. It is computed in an equal-area projection (metres) so the bandwidth <i>h</i> is a physical distance; the default uses Scott's rule <code>h = σ·n^(−1/6)</code>. KDE is descriptive — it has no significance test — and applies only when point-level records exist (NCRB tables are aggregate).</p>

          <h2 id="moran">Moran's I (spatial autocorrelation)</h2>
          <div className="formula">{"I = (n / S₀) · Σᵢ Σⱼ wᵢⱼ (xᵢ − x̄)(xⱼ − x̄) / Σᵢ (xᵢ − x̄)²,     S₀ = Σᵢ Σⱼ wᵢⱼ\nE[I] = −1 / (n − 1)"}</div>
          <p>Neighbours <i>w</i> are defined by queen contiguity (shared border or vertex), row-standardised; island districts (Andaman & Nicobar, Lakshadweep) are linked to their nearest districts. Inference uses both the normal approximation and 999 random permutations. Local Moran's I (LISA) decomposes I per district into High-High, Low-Low clusters and High-Low / Low-High outliers.</p>

          <h2 id="gistar">Getis–Ord Gi*</h2>
          <div className="formula">{"Gᵢ* = ( Σⱼ wᵢⱼ xⱼ − x̄ Σⱼ wᵢⱼ ) / ( S · √[ (n Σⱼ wᵢⱼ² − (Σⱼ wᵢⱼ)²) / (n − 1) ] )\nwith wᵢᵢ = 1,  S = √( Σ xⱼ²/n − x̄² )"}</div>
          <p>Gi* is a z-score: large positive values indicate that a district and its neighbours together have higher values than expected under spatial randomness (a <i>statistically significant high-value cluster</i>); large negative values indicate low-value clusters. Because hundreds of districts are tested at once, p-values are adjusted with the Benjamini–Hochberg false-discovery-rate procedure by default. Classes: 99/95/90% confidence hot or cold, not significant, insufficient data. Implementations are validated against PySAL/esda in the test suite.</p>

          <h2 id="dbscan">DBSCAN, HDBSCAN and K-Means</h2>
          <p><b>Feature vectors</b> per district: category rates per 100k, population density and contextual variables, log-transformed where skewed, then z-standardised <code>z = (x − μ)/σ</code> so every feature contributes comparably.</p>
          <ul>
            <li><b>K-Means</b> minimises within-cluster squared distance; k is chosen by the maximum mean silhouette over k = 2…8 unless set by the user.</li>
            <li><b>DBSCAN</b> forms clusters from points with ≥ <i>minPts</i> neighbours within radius ε; others are noise. ε defaults to a k-distance heuristic. For point records it uses the haversine metric with ε in metres.</li>
            <li><b>HDBSCAN</b> builds a hierarchy over all ε and keeps the most stable clusters, needing only a minimum cluster size.</li>
          </ul>
          <p>Clusters are labelled neutrally (Cluster A, B, C…) and described by their mean z-scores.</p>

          <h2 id="relationships">Spatial relationship analysis</h2>
          <p>Pearson's r (on log scales, with Fisher-z confidence intervals) and Spearman's ρ quantify association; an OLS model with HC3 robust standard errors estimates an elasticity. Moran's I on the residuals checks independence — significant residual autocorrelation means OLS inference is over-confident and a spatial lag/error model is needed. District similarity uses cosine similarity of category-share vectors, <code>cos(p,q) = p·q / (‖p‖‖q‖)</code>, with Jensen–Shannon distance as a divergence-based check.</p>

          <h2 id="justice">Arrest, charge-sheeting and conviction rates</h2>
          <p>Imported from NCRB <i>Crime in India</i> State/UT tables 17A (police disposal of IPC cases), 18A (court disposal) and 19A (disposal of persons arrested), taken as published .xlsx from ncrb.gov.in. Only counts are stored; each rate is recomputed and validated against NCRB's published value (differences above 0.15 percentage points are reported). For the 2023 edition all 144 published rates reproduce exactly.</p>
          <div className="formula">{"Charge-sheeting rate = cases charge-sheeted ÷ total cases disposed off by police × 100      (17A: Col.18 ÷ Col.19)\nConviction rate      = cases convicted ÷ cases in which trials were completed × 100       (18A: Col.15 ÷ Col.18)\nTrial pendency       = cases pending trial at year end ÷ total cases for trial × 100     (18A: Col.20 ÷ Col.5)\nInvestigation pendency = cases pending investigation at year end ÷ total for investigation × 100\nPersons conviction rate = persons convicted ÷ (convicted + acquitted + discharged) × 100  (19A)"}</div>
          <p><b>Aggregation.</b> Rates for India or any group of States are ratios of summed components, Σ numerator ÷ Σ denominator — never averages of State rates, which would weight small UTs like large States. Published totals rows (e.g. "Total (All India)") are skipped and recomputed from States/UTs so every figure has the same coverage.</p>
          <p><b>Interpretation.</b> Disposals in a year relate to cases registered over many earlier years; a conviction rate describes court outcomes of trials completed that year, not the fate of that year's reported crime. Persons are counted per case. These indicators describe the functioning of police and courts for aggregate units — never the guilt of any individual or group.</p>

          <h2 id="population">Population and density</h2>
          <p>Population is a denominator and context, never a crime measure. Two official sources are used, and the app always says which one a figure came from.</p>
          <ul>
            <li><b>State/UT, 2011–2036.</b> <i>Population Projections for India and States 2011–2036</i> (Report of the Technical Group on Population Projections, National Commission on Population, MoHFW, July 2020) — annual totals by sex as on 1 March. This is the series the Registrar General and NCRB use as a rate denominator between censuses.</li>
            <li><b>District.</b> Census of India 2011 Primary Census Abstract — enumerated counts of households, population, children aged 0–6, literates and workers. SC/ST columns are deliberately not imported.</li>
          </ul>
          <p><b>Extraction.</b> The projection tables print three States/UTs side by side under wrapped header cells, and the extracted header text does not reliably follow the column order. Each column block is therefore identified by matching its 2011/2016/2021/2026/2031/2036 values against the separately-labelled quinquennial table, to within the 1-thousand rounding difference between the two; a block that does not match exactly one State/UT stops the import rather than being guessed.</p>
          <div className="formula">{"density_i     = population_i / area_km2_i          (area of the boundary drawn on this map)\nshare_i       = population_i / Σⱼ population_j × 100\nsex ratio_i   = females_i / males_i × 1,000\nper lakh      = count_i / population_i × 100,000   (1 lakh = 100,000; 1 crore = 100 lakh)"}</div>
          <p><b>Districts and time.</b> Census district figures are fixed at 2011 and cannot be moved forward without assumption. 638 of the 640 Census districts match a current boundary; Jaintia Hills and Karbi Anglong were split after 2011 and are left unassigned rather than credited to one successor. 97 of the 735 current districts were created or renamed after 2011 and carry no Census figure — they are drawn as no data, never estimated into existence.</p>
          <p><b>The one derived figure.</b> A district&apos;s estimated current population scales its 2011 count by its own State/UT&apos;s projected growth, <code>p̂ᵢ,t = pᵢ,2011 × (P_s,t / P_s,2011)</code>. That assumes growth was uniform inside the State/UT and ignores district boundary changes since 2011, so it is labelled an estimate in the indicator list, on the map, in the profile and in every export. It exists because a 2015-year district crime rate divided by a 2011 denominator is worse, not because the number is precise.</p>

          <h2 id="ml">XGBoost and temporal validation</h2>
          <div className="formula">{"ŷᵢ,t = Σₖ fₖ(xᵢ,t),  fₖ ∈ regression trees\nobj = Σ ℓ_Poisson(yᵢ,t, ŷᵢ,t) + Σₖ [ γTₖ + ½λ‖wₖ‖² ]"}</div>
          <p>Units are district-years. Features use only information available before year t (lagged counts and rates, rolling means, neighbours' lagged rates, population density, static context). Models: a persistence baseline, Poisson GLM, Random Forest and gradient-boosted trees (XGBoost, Poisson objective). Random splits would leak the future into training, so validation is strictly temporal: <b>train</b> on older years, <b>validate</b> on the second-newest year, <b>test</b> once on the newest held-out year, plus expanding-window rolling-origin cross-validation. Metrics: MAE, RMSE, R², WAPE and Poisson deviance, always compared against the persistence baseline. With fewer than five years, ML is reported as unavailable.</p>

          <h2 id="shap">SHAP explanations</h2>
          <div className="formula">{"φⱼ = Σ_{S ⊆ F∖{j}} |S|!(|F|−|S|−1)!/|F|! · [ f(S ∪ {j}) − f(S) ]\nf(x) = φ₀ + Σⱼ φⱼ"}</div>
          <p>SHAP values are Shapley values: each feature's average marginal contribution to a prediction over all feature orderings, computed exactly for trees with TreeSHAP. They explain how the model uses features — not causal effects in the world.</p>

          <h2 id="ethics">Ethics & limitations</h2>
          <Card className="my-3 px-4 py-3 text-[13px] leading-relaxed text-ink">{DISCLAIMER}</Card>
          <ul>
            <li><b>Under-reporting.</b> Many incidents are never reported or registered; the gap differs by crime type (e.g. sexual violence, cyber fraud), place, gender, caste and class.</li>
            <li><b>Changes in reporting practices.</b> Online FIR facilities, women's help desks, policy directives or campaigns can raise recorded counts without any change in incidence.</li>
            <li><b>Boundary changes.</b> District creation and splits (and state reorganisations such as Telangana 2014, Ladakh 2019) break time series; police jurisdictions do not always coincide with revenue districts.</li>
            <li><b>Population denominator limitations.</b> The last completed census is 2011; later denominators are projections, and daytime/floating populations in cities are not captured.</li>
            <li><b>Dataset gaps.</b> Missing years, unmatched units and categories that change definition (e.g. IPC → BNS from 2024) are reported, not filled.</li>
            <li><b>Ecological fallacy.</b> Patterns observed for districts cannot be attributed to the individuals or communities living there.</li>
            <li><b>Correlation ≠ causation.</b> Associations with roads, lights, density or transit do not show that these features cause crime; confounders such as policing intensity and reporting access are unobserved.</li>
            <li><b>No individual prediction.</b> The system holds no individual-level data and never labels any area as "dangerous".</li>
          </ul>
        </article>
      </div>
    </div>
  );
}
