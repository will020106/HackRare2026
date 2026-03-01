"use client";

import { useState, useRef } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const VCF_ACCEPT = ".vcf,.vcf.gz";

type TriageResultItem = {
  rank: number;
  variant: string;
  score: number;
  reason: string;
  triage_note?: string | null;
  structural_risk?: string | null;
  recommended_assay?: string | null;
  uniprot_id?: string | null;
  amino_acid_position?: number | null;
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
  const [vcfFile, setVcfFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TriageResponse | null>(null);

  function handleDrag(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(e.type === "dragenter" || e.type === "dragover");
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const file = e.dataTransfer?.files?.[0];
    if (file && (file.name.endsWith(".vcf") || file.name.endsWith(".vcf.gz"))) {
      setVcfFile(file);
      setError(null);
    } else if (file) {
      setError("Please upload a .vcf or .vcf.gz file.");
    }
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) {
      setVcfFile(file);
      setError(null);
    }
  }

  function clearVcf() {
    setVcfFile(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);

    if (vcfFile) {
      const formData = new FormData();
      formData.append("file", vcfFile);
      formData.append("symptom_keyword", symptomKeyword);
      setLoading(true);
      try {
        const res = await fetch(`${API_BASE}/api/upload_vcf`, {
          method: "POST",
          body: formData,
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          const d = err.detail;
          const detail = typeof d === "string" ? d : Array.isArray(d) ? d[0]?.msg ?? res.statusText : res.statusText;
          throw new Error(detail || "VCF upload failed");
        }
        const data: TriageResponse = await res.json();
        setResult(data);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Upload failed");
      } finally {
        setLoading(false);
      }
      return;
    }

    const variants = variantsText
      .split(/[\n,;]+/)
      .map((v) => v.trim())
      .filter(Boolean);
    if (variants.length === 0) {
      setError("Enter at least one variant (e.g. 1-12345-A-T) or upload a VCF file.");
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
          scoring, and 3D structural risk (AlphaFold). Upload a VCF or paste
          variants and a symptom keyword to get a ranked heatmap.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="card">
        <h2>Run triage</h2>

        <div
          style={{ marginBottom: "1.25rem" }}
          onDragEnter={handleDrag}
          onDragLeave={handleDrag}
          onDragOver={handleDrag}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => e.key === "Enter" && fileInputRef.current?.click()}
          aria-label="Upload VCF file"
          style={{
            border: `2px dashed ${dragActive ? "var(--accent)" : "var(--border)"}`,
            borderRadius: "var(--radius)",
            padding: "1.25rem",
            textAlign: "center",
            cursor: "pointer",
            background: dragActive ? "var(--accent-light)" : "transparent",
            transition: "background 0.15s, border-color 0.15s",
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept={VCF_ACCEPT}
            onChange={handleFileChange}
            style={{ display: "none" }}
            aria-hidden
          />
          {vcfFile ? (
            <div>
              <strong>{vcfFile.name}</strong>
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); clearVcf(); }}
                style={{
                  marginLeft: "0.5rem",
                  padding: "0.2rem 0.5rem",
                  fontSize: "0.85rem",
                  cursor: "pointer",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  background: "var(--card-bg)",
                }}
              >
                Remove
              </button>
            </div>
          ) : (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>
              Drag and drop a <code>.vcf</code> or <code>.vcf.gz</code> here, or click to browse
            </p>
          )}
        </div>

        <p style={{ fontSize: "0.9rem", color: "var(--text-muted)", marginBottom: "1rem" }}>
          Or paste variants below (chr-pos-ref-alt). If a VCF is uploaded, it is used instead.
        </p>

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
            disabled={!!vcfFile}
            style={{
              width: "100%",
              padding: "0.75rem",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius)",
              fontFamily: "monospace",
              opacity: vcfFile ? 0.7 : 1,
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
          {loading ? "Running VEP annotations and 3D modeling…" : "Run triage"}
        </button>
      </form>

      {error && (
        <div className="card" style={{ borderColor: "var(--red)", color: "var(--red)" }}>
          {error}
        </div>
      )}

      {result && (
        <>
          <div className="card">
            <h2>Top 3 variants · Time saved: {result.time_saved_estimate}</h2>
            <div style={{ overflowX: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>Variant</th>
                    <th>Score</th>
                    <th>Reason</th>
                    <th>Structural risk</th>
                    <th>Recommended assay</th>
                    <th>Triage note</th>
                  </tr>
                </thead>
                <tbody>
                  {result.triage_results.slice(0, 3).map((r) => (
                    <tr key={r.rank}>
                      <td>{r.rank}</td>
                      <td><code>{r.variant}</code></td>
                      <td>{r.score}</td>
                      <td style={{ maxWidth: 320 }}>{r.reason}</td>
                      <td style={{ maxWidth: 280 }}>
                        {r.structural_risk ?? "—"}
                        {r.amino_acid_position != null && Number.isInteger(r.amino_acid_position) && (
                          <span style={{ display: "block", fontSize: "0.8em", color: "var(--text-muted)", marginTop: 2 }}>
                            1-based residue: {r.amino_acid_position}
                          </span>
                        )}
                      </td>
                      <td style={{ maxWidth: 280 }}>
                        {r.recommended_assay ?? "—"}
                      </td>
                      <td style={{ maxWidth: 360 }}>
                        {r.triage_note || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {result.triage_results.length > 3 && (
              <details style={{ marginTop: "1rem" }}>
                <summary style={{ cursor: "pointer", fontWeight: 600 }}>
                  See remaining variants ({result.triage_results.length - 3})
                </summary>
                <div style={{ overflowX: "auto", marginTop: "0.75rem" }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Rank</th>
                        <th>Variant</th>
                        <th>Score</th>
                        <th>Reason</th>
                        <th>Structural risk</th>
                        <th>Recommended assay</th>
                        <th>Triage note</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.triage_results.slice(3).map((r) => (
                        <tr key={r.rank}>
                          <td>{r.rank}</td>
                          <td><code>{r.variant}</code></td>
                          <td>{r.score}</td>
                          <td style={{ maxWidth: 320 }}>{r.reason}</td>
                          <td style={{ maxWidth: 280 }}>
                            {r.structural_risk ?? "—"}
                            {r.amino_acid_position != null && Number.isInteger(r.amino_acid_position) && (
                              <span style={{ display: "block", fontSize: "0.8em", color: "var(--text-muted)", marginTop: 2 }}>
                                1-based residue: {r.amino_acid_position}
                              </span>
                            )}
                          </td>
                          <td style={{ maxWidth: 280 }}>
                            {r.recommended_assay ?? "—"}
                          </td>
                          <td style={{ maxWidth: 360 }}>
                            {r.triage_note || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </div>

          {(() => {
            const variant = result.triage_results[0];
            const raw = variant?.uniprot_id;
            // Base UniProt ID only: alphanumeric before any dots or dashes (Ensembl IDs like ENS* break AlphaFold)
            const display_id = raw
              ? String(raw).trim().split(/[.-]/)[0].replace(/[^A-Za-z0-9]/g, "") || ""
              : "";
            const isValidUniprot =
              display_id.length > 0 && !String(raw ?? "").trim().toUpperCase().startsWith("ENS");
            if (!isValidUniprot) return null;
            const pos = variant?.amino_acid_position;
            const positionLabel =
              pos != null && Number.isInteger(pos) ? ` | Mutated Position: ${pos}` : "";
            const iframeUrl = `https://alphafold.ebi.ac.uk/entry/${display_id}`;
            return (
              <div className="card">
                <h2>
                  3D protein model (Uniprot: {display_id}
                  {positionLabel})
                </h2>
                <p style={{ fontSize: "0.85rem", color: "var(--text-muted)", marginBottom: "0.5rem" }}>
                  <a href={iframeUrl} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 600 }}>
                    Open in new tab
                  </a>
                  {" — use this if toolbox tooltips are cut off; the full viewer shows them correctly."}
                </p>
                <iframe
                  title="AlphaFold structure"
                  src={iframeUrl}
                  width="100%"
                  height={900}
                  style={{
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius)",
                    minHeight: "80vh",
                    display: "block",
                  }}
                />
              </div>
            );
          })()}
        </>
      )}
    </div>
  );
}
