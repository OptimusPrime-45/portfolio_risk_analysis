"use client";

import { useState, useRef } from "react";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { api } from "@/lib/api-client";
import type { IngestionUploadResponse } from "@/lib/types";

interface CasUploadModalProps {
  investorId: string;
  investorName: string;
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export function CasUploadModal({
  investorId,
  investorName,
  isOpen,
  onClose,
  onSuccess,
}: CasUploadModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [analysing, setAnalysing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestionUploadResponse | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  if (!isOpen) return null;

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
    if (ext !== "csv" && ext !== "json") {
      setError("Please select a valid CSV or JSON file.");
      return;
    }
    setFile(selectedFile);
    setError(null);
    setResult(null);
  };

  const handleUpload = async () => {
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const resp = await api.uploadCas(investorId, file);
      setResult(resp);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Upload failed.");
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

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-xl rounded-lg bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Upload CAS Portfolio</h2>
            <p className="text-xs text-slate-500">Client: {investorName}</p>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 text-lg font-bold"
          >
            ✕
          </button>
        </div>

        <div className="p-6 space-y-4">
          {error && (
            <div className="rounded-md bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
              {error}
            </div>
          )}

          {!result ? (
            <>
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center cursor-pointer transition-colors ${
                  dragActive
                    ? "border-indigo-500 bg-indigo-50/50"
                    : "border-slate-300 hover:border-slate-400 bg-slate-50/50"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv,.json"
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files && e.target.files[0]) {
                      handleFileSelected(e.target.files[0]);
                    }
                  }}
                />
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
                      Click to browse or drag and drop CAS file
                    </p>
                    <p className="text-xs text-slate-500 mt-1">Supports CSV or JSON format</p>
                  </div>
                )}
              </div>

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
                  {uploading ? "Ingesting..." : "Upload & Ingest"}
                </Button>
              </div>
            </>
          ) : (
            <div className="space-y-4">
              <div className="rounded-md bg-slate-50 p-4 border border-slate-200">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-slate-900">Ingestion Result</span>
                  <Badge tone={result.error_rows === 0 ? "positive" : "critical"}>
                    {result.status.toUpperCase()}
                  </Badge>
                </div>
                <div className="grid grid-cols-3 gap-2 mt-3 text-center">
                  <div className="rounded bg-white p-2 border border-slate-100">
                    <p className="text-xs text-slate-500">Total Rows</p>
                    <p className="text-base font-semibold text-slate-900">{result.total_rows}</p>
                  </div>
                  <div className="rounded bg-white p-2 border border-slate-100">
                    <p className="text-xs text-emerald-600">Valid Rows</p>
                    <p className="text-base font-semibold text-emerald-700">{result.valid_rows}</p>
                  </div>
                  <div className="rounded bg-white p-2 border border-slate-100">
                    <p className="text-xs text-red-600">Error Rows</p>
                    <p className="text-base font-semibold text-red-700">{result.error_rows}</p>
                  </div>
                </div>
              </div>

              {result.errors && result.errors.length > 0 && (
                <div className="max-h-40 overflow-y-auto rounded-md border border-slate-200 p-3 text-xs space-y-1">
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
                  {analysing ? "Re-analysing..." : "Trigger Re-Analysis & View"}
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
