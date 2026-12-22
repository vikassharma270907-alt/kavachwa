import { Component } from 'react';
import type { ErrorInfo, ReactNode } from 'react';

interface PanelErrorBoundaryProps {
  name: string;
  children: ReactNode;
}

interface PanelErrorBoundaryState {
  error: Error | null;
}

/** Keeps one broken panel from blanking the whole control tower. */
export class PanelErrorBoundary extends Component<PanelErrorBoundaryProps, PanelErrorBoundaryState> {
  state: PanelErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): PanelErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(`[${this.props.name}] render failed`, error, info.componentStack);
  }

  private reset = () => this.setState({ error: null });

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="h-full rounded-xl border border-[#F43F5E]/30 bg-[#111827] p-4 flex flex-col gap-2">
        <p className="text-[13px] font-semibold text-[#FDA4AF]">{this.props.name} could not render</p>
        <p className="text-[11.5px] text-[#94A3B8] font-mono break-words">{this.state.error.message}</p>
        <button
          type="button"
          onClick={this.reset}
          className="self-start rounded-md border border-borderSubtle bg-[#162033] px-2.5 py-1 text-[11.5px] text-[#E2E8F0] hover:bg-[#1E293B] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
        >
          Try again
        </button>
      </div>
    );
  }
}
