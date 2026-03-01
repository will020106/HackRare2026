"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

interface VariantAnalysis {
  vcv: string;
  gene: string | null;
  rsid: string | null;
  submitter_counts: {
    pathogenic: number;
    likely_pathogenic: number;
    uncertain_significance: number;
    likely_benign: number;
    benign: number;
    total: number;
  };
  manual_inputs: {
    submitter_counts: Record<string, number>;
    review_status: { stars: number | null; text: string };
    af: { max_af: number | null; popmax_population: string | null; threshold: number };
    review_weight: number;
  };
  derived: {
    has_PLP: boolean;
    has_VUS: boolean;
    has_BLB: boolean;
    severity_class: string;
    severity_value: number;
    max_vote_share: number;
    dispersion: number;
    review_status: { stars: number | null; text: string };
    af_sanity: {
      max_af: number | null;
      popmax_population: string | null;
      threshold: number;
      af_redflag: boolean | null;
      af_note: string;
    };
  };
  conflict_score: { score: number; breakdown: string[] };
  reasons: string[];
}

function severityBadge(cls: string) {
  if (cls.includes("P/LP vs B/LB")) return "badge badge-red";
  if (cls.includes("P/LP vs VUS")) return "badge badge-orange";
  if (cls.includes("VUS vs B/LB")) return "badge badge-orange";
  return "badge badge-gray";
}

function Stars({ count }: { count: number | null }) {
  if (count === null) return <span>N/A</span>;
  return <span>{"\u2605".repeat(count)}{"\u2606".repeat(4 - count)}</span>;
}

export default function VariantPage() {
  const params = useParams();
  const vcv = params.vcv as string;

  const [data, setData] = useState<VariantAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (vcv !== "VCV000055441") {
      setError("Demo only supports VCV000055441");
      setLoading(false);
      return;
    }

    fetch(`${API_BASE}/api/variant/${vcv}`)
      .then((r) => {
        if (!r.ok) throw new Error(`API returned ${r.status}`);
        return r.json();
      })
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [vcv]);

  if (loading) return <div className="loading">Loading analysis...</div>;
  if (error) return (
    <div className="container">
      <div className="error">{error}</div>
      <p style={{ textAlign: "center", marginTop: "1rem" }}>
        <Link href="/">Back to home</Link>
      </p>
    </div>
  );
  if (!data) return null;

  const d = data.derived;
  const mi = data.manual_inputs;

  return (
    <div className="container">
      {/* Header */}
      <div style={{ marginBottom: "1.5rem" }}>
        <Link href="/" style={{ fontSize: "0.85rem" }}>&larr; Home</Link>
        <h1 style={{ fontSize: "1.75rem", marginTop: "0.5rem" }}>
          {data.vcv}
          {data.gene && <span style={{ color: "var(--text-muted)", fontWeight: 400, marginLeft: "0.75rem", fontSize: "1.1rem" }}>{data.gene}</span>}
        </h1>
        {data.rsid && <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>{data.rsid}</p>}
      </div>

      {/* Conflict Score */}
      <div className="card">
        <div className="score-ring">
          <div className="value">{data.conflict_score.score.toFixed(1)}</div>
          <div className="label">Conflict Score (0–100)</div>
        </div>
        <details style={{ marginTop: "0.75rem" }}>
          <summary style={{ cursor: "pointer", fontSize: "0.85rem", color: "var(--text-muted)" }}>Score breakdown</summary>
          <ul style={{ listStyle: "none", padding: "0.5rem 0", fontSize: "0.85rem", color: "var(--text-muted)" }}>
            {data.conflict_score.breakdown.map((line, i) => (
              <li key={i} style={{ padding: "0.15rem 0" }}>{line}</li>
            ))}
          </ul>
        </details>
      </div>

      {/* Manual Inputs */}
      <div className="card">
        <h2>Assumptions / Manual Inputs</h2>
        <p style={{ fontSize: "0.82rem", color: "var(--text-muted)", marginBottom: "1rem" }}>
          These values are manually entered placeholders. Edit <code>backend/app/manual_data.py</code> to change them.
        </p>
        <dl className="kv-grid">
          <dt>Pathogenic</dt>
          <dd>{mi.submitter_counts.pathogenic}</dd>
          <dt>Likely Pathogenic</dt>
          <dd>{mi.submitter_counts.likely_pathogenic}</dd>
          <dt>VUS</dt>
          <dd>{mi.submitter_counts.uncertain_significance}</dd>
          <dt>Likely Benign</dt>
          <dd>{mi.submitter_counts.likely_benign}</dd>
          <dt>Benign</dt>
          <dd>{mi.submitter_counts.benign}</dd>
          <dt>Review Status</dt>
          <dd><Stars count={mi.review_status.stars} /> {mi.review_status.text}</dd>
          <dt>Max AF</dt>
          <dd>{mi.af.max_af !== null ? mi.af.max_af : "N/A"}</dd>
          <dt>Popmax Population</dt>
          <dd>{mi.af.popmax_population || "N/A"}</dd>
          <dt>AF Threshold</dt>
          <dd>{mi.af.threshold}</dd>
          <dt>Review Weight</dt>
          <dd>{mi.review_weight}</dd>
        </dl>
      </div>

      {/* Derived Features */}
      <div className="card">
        <h2>Derived Features</h2>
        <dl className="kv-grid">
          <dt>Severity</dt>
          <dd>
            <span className={severityBadge(d.severity_class)}>{d.severity_class}</span>
            <span style={{ marginLeft: "0.5rem", fontSize: "0.85rem", color: "var(--text-muted)" }}>({d.severity_value})</span>
          </dd>
          <dt>Presence Flags</dt>
          <dd style={{ fontSize: "0.85rem" }}>
            P/LP: {d.has_PLP ? "Yes" : "No"} &middot; VUS: {d.has_VUS ? "Yes" : "No"} &middot; B/LB: {d.has_BLB ? "Yes" : "No"}
          </dd>
          <dt>Max Vote Share</dt>
          <dd>{(d.max_vote_share * 100).toFixed(1)}%</dd>
          <dt>Dispersion</dt>
          <dd>{d.dispersion.toFixed(4)}</dd>
          <dt>Review Status</dt>
          <dd><Stars count={d.review_status.stars} /> {d.review_status.text}</dd>
          <dt>AF Redflag</dt>
          <dd>
            {d.af_sanity.af_redflag === null ? (
              <span className="badge badge-gray">N/A</span>
            ) : d.af_sanity.af_redflag ? (
              <span className="badge badge-red">Yes</span>
            ) : (
              <span className="badge badge-green">No</span>
            )}
          </dd>
          <dt>AF Note</dt>
          <dd style={{ fontSize: "0.85rem" }}>{d.af_sanity.af_note}</dd>
        </dl>
      </div>

      {/* Submission Counts Table */}
      <div className="card">
        <h2>Submission Counts</h2>
        <table>
          <thead>
            <tr>
              <th>Classification</th>
              <th>Count</th>
              <th>Share</th>
            </tr>
          </thead>
          <tbody>
            {[
              ["Pathogenic", data.submitter_counts.pathogenic],
              ["Likely Pathogenic", data.submitter_counts.likely_pathogenic],
              ["Uncertain Significance", data.submitter_counts.uncertain_significance],
              ["Likely Benign", data.submitter_counts.likely_benign],
              ["Benign", data.submitter_counts.benign],
            ].map(([label, count]) => (
              <tr key={label as string}>
                <td>{label}</td>
                <td>{count as number}</td>
                <td>
                  {data.submitter_counts.total > 0
                    ? (((count as number) / data.submitter_counts.total) * 100).toFixed(1) + "%"
                    : "—"}
                </td>
              </tr>
            ))}
            <tr style={{ fontWeight: 600 }}>
              <td>Total</td>
              <td>{data.submitter_counts.total}</td>
              <td>100%</td>
            </tr>
          </tbody>
        </table>
      </div>

      {/* Reasons */}
      <div className="card">
        <h2>Reasons</h2>
        <ul className="reasons-list">
          {data.reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
