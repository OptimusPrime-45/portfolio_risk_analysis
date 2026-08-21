"use client";

import { useState, useRef, useEffect } from "react";
import { Badge, Button } from "@/components/ui";
import { api } from "@/lib/api-client";
import type { IngestionUploadResponse, Investor } from "@/lib/types";

interface CasUploadModalProps {
  investorId?: string;
  investorName?: string;
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export function CasUploadModal({
  investorId: initialInvestorId,
  investorName: initialInvestorName,
  isOpen,
  onClose,
  onSuccess,
}: CasUploadModalProps) {
  const [tab, setTab] = useState<"existing" | "new">(initialInvestorId ? "existing" : "new");
  const [selectedInvestorId, setSelectedInvestorId] = useState<string>(initialInvestorId || "");
  const [investors, setInvestors] = useState<Investor[]>([]);
  const [loadingInvestors, setLoadingInvestors] = useState(false);

  // New Investor Form State
  const [newFullName, setNewFullName] = useState("Abhish Avarti");
  const [newClientCode, setNewClientCode] = useState("INV-ABHISH-01");
  const [newEmail, setNewEmail] = useState("abhish@example.com");
  const [newPassword, setNewPassword] = useState("password123");
  const [newRiskCategory, setNewRiskCategory] = useState("moderate");
  const [newSegment, setNewSegment] = useState("affluent");
  const [newHorizon, setNewHorizon] = useState("10");

  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [analysing, setAnalysing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestionUploadResponse | null>(null);
  const [createdInvestorInfo, setCreatedInvestorInfo] = useState<{
    name: string;
    email: string;
    clientCode: string;
    password?: string;
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (initialInvestorId) {
      setSelectedInvestorId(initialInvestorId);
      setTab("existing");
    } else if (isOpen) {
      setLoadingInvestors(true);
      api
        .investors()
        .then((data) => {
          setInvestors(data);
          if (data.length > 0 && !selectedInvestorId) {
            setSelectedInvestorId(data[0].id);
          }
        })
        .catch(() => setInvestors([]))
        .finally(() => setLoadingInvestors(false));
    }
  }, [initialInvestorId, isOpen]);

  useEffect(() => {
    if (file && (file.type.startsWith("image/") || file.name.match(/\.(png|jpg|jpeg|webp)$/i))) {
      const url = URL.createObjectURL(file);
      setPreviewUrl(url);
      return () => URL.revokeObjectURL(url);
    } else {
      setPreviewUrl(null);
    }
  }, [file]);

  if (!isOpen) return null;

  const currentInvestor = investors.find((inv) => inv.id === selectedInvestorId);
  const displayName = initialInvestorName || currentInvestor?.full_name || "Select Client";

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === "dragenter" || e.type === "dragover") {
      setDragActive(true);
    } else if (e.type === "dragleave") {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileSelected(e.dataTransfer.files[0]);
    }
  };

  const handleFileSelected = (selectedFile: File) => {
    const ext = selectedFile.name.split(".").pop()?.toLowerCase();
    const validExts = ["csv", "json", "xlsx", "png", "jpg", "jpeg", "webp", "pdf"];
    if (!ext || !validExts.includes(ext)) {
      setError("Please select a valid CAS statement (Image, PDF, CSV, JSON, or XLSX).");
      return;
    }
    setFile(selectedFile);
    setError(null);
    setResult(null);
  };

  const handleUpload = async () => {
    if (!file) {
      setError("Please select a CAS statement file to upload.");
      return;
    }

    setUploading(true);
    setError(null);

    try {
      let targetInvestorId = selectedInvestorId;

      // Mode: Onboard New Investor
      if (tab === "new" && !initialInvestorId) {
        if (!newFullName || !newClientCode || !newEmail) {
          throw new Error("Full name, client code, and email are required to onboard an investor.");
        }

        const created = await api.createInvestor({
          client_code: newClientCode.trim().toUpperCase(),
          full_name: newFullName.trim(),
          email: newEmail.trim().toLowerCase(),
          password: newPassword.trim() || "password123",
          age_band: "35-45",
          risk_category: newRiskCategory,
          investment_objective: "growth",
          segment: newSegment,
          investment_horizon_years: Number(newHorizon) || 10,
          kyc_status: "verified",
        });

        targetInvestorId = created.id;
        setCreatedInvestorInfo({
          name: created.full_name,
          email: created.email || newEmail,
          clientCode: created.client_code,
          password: newPassword.trim() || "password123",
        });
      }

      if (!targetInvestorId) {
        throw new Error("Target investor could not be identified.");
      }

      // Ingest CAS statement
      const resp = await api.uploadCas(targetInvestorId, file);
      setResult(resp);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Upload & ingestion failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleTriggerAnalysis = async () => {
    setAnalysing(true);
    setError(null);
    try {
      await api.runBatchAnalysis("my_book");
      if (onSuccess) onSuccess();
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Re-analysis failed.");
    } finally {
      setAnalysing(false);
    }
  };

  const isImageFile = file && (file.type.startsWith("image/") || file.name.match(/\.(png|jpg|jpeg|webp)$/i));

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-2xl rounded-xl bg-white shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4 bg-slate-50/50">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              CAS Statement Ingestion &amp; Onboarding
            </h2>
            <p className="text-xs text-slate-500">
              Extract mutual fund holdings, normalize asset taxonomy, and activate investor login.
            </p>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 text-lg font-bold p-1"
          >
            ✕
          </button>
        </div>

        <div className="p-6 space-y-4 overflow-y-auto flex-1">
          {error && (
            <div className="rounded-md bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
              {error}
            </div>
          )}

          {!initialInvestorId && !result && (
            <div className="flex rounded-lg bg-slate-100 p-1 mb-2">
              <button
                type="button"
                onClick={() => setTab("new")}
                className={`flex-1 rounded-md py-1.5 text-xs font-semibold transition-all ${
                  tab === "new"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-500 hover:text-slate-900"
                }`}
              >
                + Onboard New Investor from CAS
              </button>
              <button
                type="button"
                onClick={() => setTab("existing")}
                className={`flex-1 rounded-md py-1.5 text-xs font-semibold transition-all ${
                  tab === "existing"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-500 hover:text-slate-900"
                }`}
              >
                Existing Client Update
              </button>
            </div>
          )}

          {!result ? (
            <>
              {/* Form: New Investor Profile */}
              {tab === "new" && !initialInvestorId && (
                <div className="rounded-lg border border-slate-200 bg-slate-50/50 p-4 space-y-3">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                    Investor Profile &amp; Login Setup
                  </p>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Full Name *
                      </label>
                      <input
                        type="text"
                        value={newFullName}
                        onChange={(e) => setNewFullName(e.target.value)}
                        placeholder="e.g. Abhish Avarti"
                        className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-xs focus:border-slate-900 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Client Code *
                      </label>
                      <input
                        type="text"
                        value={newClientCode}
                        onChange={(e) => setNewClientCode(e.target.value)}
                        placeholder="e.g. INV-ABHISH-01"
                        className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-xs uppercase font-mono focus:border-slate-900 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Email Address (Investor Login) *
                      </label>
                      <input
                        type="email"
                        value={newEmail}
                        onChange={(e) => setNewEmail(e.target.value)}
                        placeholder="e.g. abhish@example.com"
                        className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-xs focus:border-slate-900 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Investor Login Password *
                      </label>
                      <input
                        type="text"
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        placeholder="e.g. password123"
                        className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-mono shadow-xs focus:border-slate-900 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Risk Category
                      </label>
                      <select
                        value={newRiskCategory}
                        onChange={(e) => setNewRiskCategory(e.target.value)}
                        className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-xs capitalize focus:border-slate-900 focus:outline-none"
                      >
                        <option value="conservative">Conservative</option>
                        <option value="moderate">Moderate</option>
                        <option value="aggressive">Aggressive</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Client Segment
                      </label>
                      <select
                        value={newSegment}
                        onChange={(e) => setNewSegment(e.target.value)}
                        className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-xs capitalize focus:border-slate-900 focus:outline-none"
                      >
                        <option value="retail">Retail</option>
                        <option value="affluent">Affluent</option>
                        <option value="HNI">HNI</option>
                      </select>
                    </div>
                  </div>
                </div>
              )}

              {/* Form: Select Existing Investor */}
              {tab === "existing" && !initialInvestorId && (
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Select Client / Investor *
                  </label>
                  {loadingInvestors ? (
                    <p className="text-xs text-slate-500">Loading client book...</p>
                  ) : (
                    <select
                      value={selectedInvestorId}
                      onChange={(e) => setSelectedInvestorId(e.target.value)}
                      className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-xs focus:border-slate-900 focus:outline-none"
                    >
                      {investors.map((inv) => (
                        <option key={inv.id} value={inv.id}>
                          {inv.full_name} ({inv.client_code}) - {inv.risk_category}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              )}

              {/* File Dropzone */}
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center cursor-pointer transition-colors ${
                  dragActive
                    ? "border-slate-900 bg-slate-100"
                    : "border-slate-300 hover:border-slate-400 bg-slate-50/50"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.pdf,.csv,.json,.xlsx"
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files && e.target.files[0]) {
                      handleFileSelected(e.target.files[0]);
                    }
                  }}
                />

                {previewUrl ? (
                  <div className="space-y-2">
                    <img
                      src={previewUrl}
                      alt="CAS Preview"
                      className="max-h-48 max-w-full rounded-md border border-slate-200 object-contain mx-auto shadow-xs"
                    />
                    <p className="text-xs font-semibold text-slate-800">{file?.name}</p>
                    <p className="text-[11px] text-slate-500">
                      CAS Image Statement · Click or drop another file to replace
                    </p>
                  </div>
                ) : (
                  <>
                    <svg
                      className="h-10 w-10 text-slate-400 mb-2"
                      fill="none"
                      viewBox="0 0 24 24"
                      stroke="currentColor"
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={1.5}
                        d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
                      />
                    </svg>
                    {file ? (
                      <div>
                        <p className="text-sm font-medium text-slate-900">{file.name}</p>
                        <p className="text-xs text-slate-500">
                          {(file.size / 1024).toFixed(1)} KB · Click or drag another file to replace
                        </p>
                      </div>
                    ) : (
                      <div>
                        <p className="text-sm font-medium text-slate-700">
                          Click to browse or drag and drop CAS statement
                        </p>
                        <p className="text-xs text-slate-500 mt-1">
                          Supports CAMS/KFintech CAS Images (PNG, JPG), PDF, CSV, or JSON
                        </p>
                      </div>
                    )}
                  </>
                )}
              </div>

              {isImageFile && (
                <div className="rounded-md bg-indigo-50/60 p-3 border border-indigo-100 flex items-start gap-2">
                  <span className="text-indigo-600 text-sm font-bold">ℹ</span>
                  <div className="text-xs text-indigo-900">
                    <p className="font-semibold">CAS Extraction &amp; Taxonomy Normalization</p>
                    <p className="text-indigo-700 mt-0.5">
                      The parser extracts AMC names, folio numbers, units, NAV, and market values, then normalizes the portfolio into standard equity, debt, and hybrid asset classes.
                    </p>
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-3 pt-2">
                <Button variant="ghost" onClick={onClose} disabled={uploading}>
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  onClick={handleUpload}
                  disabled={!file || uploading}
                  loading={uploading}
                >
                  {uploading
                    ? isImageFile
                      ? "Extracting & Ingesting..."
                      : "Ingesting..."
                    : tab === "new"
                    ? "Onboard & Ingest CAS"
                    : "Extract & Ingest CAS"}
                </Button>
              </div>
            </>
          ) : (
            /* Ingestion Results & Account Credentials View */
            <div className="space-y-4">
              <div className="rounded-lg bg-slate-50 p-4 border border-slate-200">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-900">
                    Extraction &amp; Ingestion Summary
                  </span>
                  <Badge tone={result.error_rows === 0 ? "positive" : "critical"}>
                    {result.status.toUpperCase()}
                  </Badge>
                </div>
                <div className="grid grid-cols-3 gap-2 mt-3 text-center">
                  <div className="rounded bg-white p-2.5 border border-slate-100 shadow-2xs">
                    <p className="text-xs text-slate-500">Holdings Extracted</p>
                    <p className="text-base font-bold text-slate-900">{result.total_rows}</p>
                  </div>
                  <div className="rounded bg-white p-2.5 border border-slate-100 shadow-2xs">
                    <p className="text-xs text-emerald-600">Normalized Holdings</p>
                    <p className="text-base font-bold text-emerald-700">{result.valid_rows}</p>
                  </div>
                  <div className="rounded bg-white p-2.5 border border-slate-100 shadow-2xs">
                    <p className="text-xs text-red-600">Errors</p>
                    <p className="text-base font-bold text-red-700">{result.error_rows}</p>
                  </div>
                </div>
              </div>

              {/* Login Credentials Card for Newly Onboarded Investor */}
              {createdInvestorInfo && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-4 space-y-2">
                  <div className="flex items-center gap-2">
                    <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-600 text-xs font-bold text-white">
                      ✓
                    </span>
                    <p className="text-xs font-semibold text-emerald-900">
                      Investor Account Activated
                    </p>
                  </div>
                  <p className="text-xs text-emerald-800">
                    The investor can now sign in at the Investor Portal using these credentials:
                  </p>
                  <div className="rounded-md bg-white p-3 border border-emerald-100 text-xs space-y-1 font-mono">
                    <p className="text-slate-800">
                      <strong className="font-sans font-semibold text-slate-600">Investor:</strong> {createdInvestorInfo.name} ({createdInvestorInfo.clientCode})
                    </p>
                    <p className="text-slate-800">
                      <strong className="font-sans font-semibold text-slate-600">Email:</strong> {createdInvestorInfo.email}
                    </p>
                    <p className="text-slate-800">
                      <strong className="font-sans font-semibold text-slate-600">Password:</strong> {createdInvestorInfo.password}
                    </p>
                  </div>
                </div>
              )}

              {result.errors && result.errors.length > 0 && (
                <div className="max-h-36 overflow-y-auto rounded-md border border-slate-200 p-3 text-xs space-y-1">
                  <p className="font-semibold text-red-700">Error Details:</p>
                  {result.errors.map((err, idx) => (
                    <div key={idx} className="text-slate-600">
                      Row {err.row}: <span className="font-mono">{err.field}</span> - {err.reason}
                    </div>
                  ))}
                </div>
              )}

              <div className="flex items-center justify-between pt-2">
                <Button variant="ghost" onClick={onClose} disabled={analysing}>
                  Close
                </Button>
                <Button
                  variant="primary"
                  onClick={handleTriggerAnalysis}
                  loading={analysing}
                  disabled={analysing}
                >
                  {analysing ? "Triggering Engine..." : "Trigger Re-Analysis & Push to Action Queue"}
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
