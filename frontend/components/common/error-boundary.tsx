"use client";

import * as React from "react";
import { ErrorState } from "./states";

/**
 * Class-component error boundary. Next's `error.tsx` covers a whole route
 * segment; this one lets a single widget (a chart, a drawer) fail without
 * taking the screen with it.
 */

interface ErrorBoundaryProps {
  children: React.ReactNode;
  /** Custom render for the failed state. */
  fallback?: (error: Error, reset: () => void) => React.ReactNode;
  /** Reported to the console; wire to telemetry later. */
  onError?: (error: Error, info: React.ErrorInfo) => void;
  title?: string;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends React.Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    this.props.onError?.(error, info);
    if (process.env.NODE_ENV !== "production") {
      console.error("ErrorBoundary caught:", error, info.componentStack);
    }
  }

  reset = () => this.setState({ error: null });

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    if (this.props.fallback) return this.props.fallback(error, this.reset);
    return (
      <ErrorState
        error={error}
        title={this.props.title ?? "This section could not be displayed"}
        onRetry={this.reset}
      />
    );
  }
}
