import { Component, type ReactNode } from "react";
import { ErrorState } from "@/components/ui/primitives";

export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("[BharatCrime GIS] render error", error);
  }

  render() {
    if (this.state.error)
      return <ErrorState className="h-96" error={this.state.error} onRetry={() => this.setState({ error: null })} />;
    return this.props.children;
  }
}
