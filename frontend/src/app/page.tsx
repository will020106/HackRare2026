"use client";

import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type TriageResultItem = {
  rank: number;
  variant: string;
  score: number;
  reason: string;
  triage_note?: string | null;
};

type TriageResponse = {
  triage_results: TriageResultItem[];
  time_saved_estimate: string;
};

export default function Home() {
  const [variantsText, setVariantsText] = useState(
    "1-12345-A-T\n21-26960070-G-A"
  );
  const [symptomKeyword, setSymptomKeyword] = useState("Seizures");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TriageResponse | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    const variants = variantsText
      .split(/[\n,;]+/)
      .map((v) => v.trim())
      .filter(Boolean);
    if (variants.length === 0) {
      setError("Enter at least one variant (e.g. 1-12345-A-T).");
      return;
    }
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/triage`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          variants,
          symptom_keyword: symptomKeyword,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || res.statusText || "Triage request failed");
      }
      const data: TriageResponse = await res.json();
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="container">
      <header className="hero">
        <h1>Genomic Triage Pipeline</h1>
        <p>
          Ranked variant triage for rare disease — VEP, MyGene, weighted
          scoring. Paste variants and a symptom keyword to get a ranked
          heatmap.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="card">
        <h2>Run triage</h2>
        <div style={{ marginBottom: "1rem" }}>
          <label htmlFor="variants" style={{ display: "block", marginBottom: "0.5rem", fontWeight: 600 }}>
            Variants (chr-pos-ref-alt, one per line or comma-separated)
          </label>
          <textarea
            id="variants"
            value={variantsText}
            onChange={(e) => setVariantsText(e.target.value)}
            rows={4}
            placeholder="1-12345-A-T&#10;21-26960070-G-A"
            style={{
              width: "100%",
              padding: "0.75rem",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius)",
              fontFamily: "monospace",
            }}
          />
        </div>
        <div style={{ marginBottom: "1.25rem" }}>
          <label htmlFor="symptom" style={{ display: "block", marginBottom: "0.5rem", fontWeight: 600 }}>
            Primary symptom keyword
          </label>
          <input
            id="symptom"
            type="text"
            value={symptomKeyword}
            onChange={(e) => setSymptomKeyword(e.target.value)}
            placeholder="e.g. Seizures"
            style={{
              width: "100%",
              padding: "0.75rem",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius)",
            }}
          />
        </div>
        <button type="submit" className="btn" disabled={loading}>
          {loading ? "Running triage…" : "Run triage"}
        </button>
      </form>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          {error}
        </div>
      )}

      {result && (
        <div className="card">
          <h2>Ranked results · Time saved: {result.time_saved_estimate}</h2>
          <table>
            <thead>
              <tr>
                <th>Rank</th>
                <th>Variant</th>
                <th>Score</th>
                <th>Reason</th>
                <th>Triage note</th>
              </tr>
            </thead>
            <tbody>
              {result.triage_results.map((r) => (
                <tr key={r.rank}>
                  <td>{r.rank}</td>
                  <td><code>{r.variant}</code></td>
                  <td>{r.score}</td>
                  <td style={{ maxWidth: 320 }}>{r.reason}</td>
                  <td style={{ maxWidth: 360 }}>
                    {r.triage_note || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
